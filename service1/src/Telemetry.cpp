#include "Telemetry.h"
#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QRegularExpression>
#include <QUuid>
#include <iterator>

namespace msa {
namespace {
constexpr double bounds[] = {.005, .01, .025, .05, .1, .25, 1, 5};

QByteArray randomHex() {
    return QUuid::createUuid().toRfc4122().toHex();
}
} // namespace

Span::Span(const QByteArray& incoming)
    : trace(randomHex()), id(randomHex().left(16)),
      started(QDateTime::currentMSecsSinceEpoch() * 1000000), sampled(true) {
    elapsed.start();
    static const QRegularExpression format("^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$");
    const auto match = format.match(QString::fromLatin1(incoming));
    if (match.hasMatch() && match.captured(1) != QString(32, '0') &&
        match.captured(2) != QString(16, '0')) {
        trace = match.captured(1).toLatin1();
        parent = match.captured(2).toLatin1();
        sampled = (match.captured(3).toInt(nullptr, 16) & 1) != 0;
    }
}

QByteArray Span::header() const {
    return "00-" + trace + "-" + id + (sampled ? "-01" : "-00");
}

void Span::finish(QNetworkAccessManager& network, const QString& name, int kind, int status) const {
    const auto endpoint = qEnvironmentVariable("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT");
    if (endpoint.isEmpty() || !sampled)
        return;

    const QJsonObject code{{"key", "http.response.status_code"},
                           {"value", QJsonObject{{"intValue", QString::number(status)}}}};
    QJsonObject data{{"traceId", QString::fromLatin1(trace)},
                     {"spanId", QString::fromLatin1(id)},
                     {"name", name},
                     {"kind", kind},
                     {"startTimeUnixNano", QString::number(started)},
                     {"endTimeUnixNano", QString::number(started + elapsed.nsecsElapsed())},
                     {"attributes", QJsonArray{code}},
                     {"status", QJsonObject{{"code", status >= 500 ? 2 : 0}}}};
    if (!parent.isEmpty())
        data.insert("parentSpanId", QString::fromLatin1(parent));

    const QJsonObject service{{"key", "service.name"},
                              {"value", QJsonObject{{"stringValue", "service1"}}}};
    const QJsonObject scope{{"spans", QJsonArray{data}}};
    const QJsonObject resource{{"resource", QJsonObject{{"attributes", QJsonArray{service}}}},
                               {"scopeSpans", QJsonArray{scope}}};
    const QJsonDocument payload(QJsonObject{{"resourceSpans", QJsonArray{resource}}});
    QNetworkRequest request{QUrl(endpoint)};
    request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    request.setTransferTimeout(2000);
    auto* reply = network.post(request, payload.toJson(QJsonDocument::Compact));
    QObject::connect(reply, &QNetworkReply::finished, reply, &QObject::deleteLater);
}

void Telemetry::observe(int status, double seconds) {
    auto& series = responses[status];
    ++series.count;
    series.sum += seconds;
    for (size_t i = 0; i < std::size(bounds); ++i)
        if (seconds <= bounds[i])
            ++series.buckets[i];
}

QByteArray Telemetry::metrics() const {
    QByteArray output = "# TYPE msa_http_requests_total counter\n"
                        "# TYPE msa_http_request_duration_seconds histogram\n";
    for (auto iter = responses.cbegin(); iter != responses.cend(); ++iter) {
        const auto label = "status=\"" + QByteArray::number(iter.key()) + "\"";
        const auto& series = iter.value();
        const QByteArray histogram = "msa_http_request_duration_seconds";
        output +=
            "msa_http_requests_total{" + label + "} " + QByteArray::number(series.count) + '\n';
        for (size_t i = 0; i < std::size(bounds); ++i)
            output += histogram + "_bucket{" + label + ",le=\"" + QByteArray::number(bounds[i]) +
                      "\"} " + QByteArray::number(series.buckets[i]) + '\n';
        output += histogram + "_bucket{" + label + ",le=\"+Inf\"} " +
                  QByteArray::number(series.count) + '\n';
        output += histogram + "_count{" + label + "} " + QByteArray::number(series.count) + '\n';
        output +=
            histogram + "_sum{" + label + "} " + QByteArray::number(series.sum, 'g', 16) + '\n';
    }
    return output;
}
} // namespace msa
