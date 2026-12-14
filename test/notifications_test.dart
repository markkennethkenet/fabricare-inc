import 'dart:async';
import 'dart:io';

import 'package:fabricare/models/app_notification.dart';
import 'package:fabricare/services/notification_service.dart';
import 'package:fabricare/services/sse/sse_client_io.dart';
import 'package:fabricare/services/sse/sse_event.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('event stream parser reads events as the server writes them', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final release = Completer<void>();
    server.listen((request) async {
      request.response.headers.contentType =
          ContentType('text', 'event-stream');
      request.response.bufferOutput = false;
      request.response.write('retry: 3000\n\n: keep-alive\n\n');
      request.response.write(
          'id: 7\nevent: notification\ndata: {"id":7}\n\n');
      await request.response.flush();
      await release.future; // hold the connection open like the real stream
      request.response.write('event: unread\ndata: {"unread_count":1}\n\n');
      await request.response.close();
    });
    final events = <SseEvent>[];
    final first = Completer<void>();
    final done = Completer<void>();
    openEventStream(Uri.parse('http://127.0.0.1:${server.port}/s')).listen(
      (e) {
        events.add(e);
        if (!first.isCompleted) first.complete();
      },
      onDone: done.complete,
    );
    await first.future; // arrives before the server finishes the response
    expect(events.single.event, 'notification');
    expect(events.single.data, '{"id":7}');
    expect(events.single.id, '7');
    release.complete();
    await done.future;
    expect(events.last.event, 'unread');
    await server.close(force: true);
  });

  test('a refused stream reports its status code', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((request) {
      request.response.statusCode = 401;
      request.response.close();
    });
    await expectLater(
      openEventStream(Uri.parse('http://127.0.0.1:${server.port}/s')),
      emitsError(isA<SseOpenException>()
          .having((e) => e.statusCode, 'statusCode', 401)),
    );
    await server.close(force: true);
  });

  test('live events update the list, badge and banner once each', () async {
    final service = NotificationService.instance;
    final banners = <AppNotification>[];
    final sub = service.incoming.listen(banners.add);
    const event =
        '{"id":12,"type":"security","title":"New sign-in","body":"","activity_log_id":4,"is_read":false,"created_at":1700000000000,"read_at":null}';
    service.handleEvent('notification', event);
    service.handleEvent('notification', event); // reconnect replays: ignored
    service.handleEvent('unread', '{"unread_count":3}');
    service.handleEvent('unread', 'not json');
    await Future<void>.delayed(Duration.zero);
    expect(service.items.map((n) => n.id), [12]);
    expect(service.unreadCount, 3);
    expect(banners.single.title, 'New sign-in');
    expect(banners.single.icon, isNotNull);
    await sub.cancel();
  });
}
