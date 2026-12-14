import 'dart:async';
import 'dart:js_interop';

import 'package:web/web.dart' as web;

import 'sse_event.dart';

/// Browsers: the built-in EventSource. Its own reconnect is turned off (the
/// source is closed on the first error) so the app can fetch a fresh ticket.
Stream<SseEvent> openEventStream(Uri url) {
  web.EventSource? source;
  final controller = StreamController<SseEvent>();
  controller.onListen = () {
    final events = web.EventSource(url.toString());
    source = events;
    for (final name in const ['notification', 'unread']) {
      events.addEventListener(
        name,
        (web.MessageEvent e) {
          controller.add(SseEvent(name, (e.data as JSString?)?.toDart ?? '',
              e.lastEventId.isEmpty ? null : e.lastEventId));
        }.toJS,
      );
    }
    events.onerror = (web.Event _) {
      events.close();
      if (!controller.isClosed) controller.close();
    }.toJS;
  };
  controller.onCancel = () => source?.close();
  return controller.stream;
}
