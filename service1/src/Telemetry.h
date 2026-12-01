#pragma once
#include <QByteArray>
#include <QElapsedTimer>
#include <QMap>
#include <QString>

class QNetworkAccessManager;

namespace msa {
struct Span {
    QByteArray trace;
    QByteArray id;
    QByteArray parent;
    qint64 started;
    QElapsedTimer elapsed;
    bool sampled;

    explicit Span(const QByteArray& incoming = {});
    QByteArray header() const;
    void finish(QNetworkAccessManager& network, const QString& name, int kind, int status) const;
};

class Telemetry {
    struct Series {
        quint64 count = 0;
        double sum = 0;
        quint64 buckets[8]{};
    };

    QMap<int, Series> responses;

public:

    void observe(int status, double seconds);
    QByteArray metrics() const;
};
} // namespace msa
