#pragma once
#include "Telemetry.h"
#include <QPointer>
#include <memory>
class QHttpServerResponder;
class QTcpSocket;

namespace msa {
struct Reply;

struct Client {
    std::shared_ptr<QHttpServerResponder> responder;
    QPointer<QTcpSocket> socket;
    bool head;
    Telemetry* telemetry;
    QNetworkAccessManager* exporter;
    Span span;
    QString route;

    void send(const Reply& result) const;
};
} // namespace msa
