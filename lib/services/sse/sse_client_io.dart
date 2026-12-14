import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'sse_event.dart';

/// Phones and desktops: read the event stream from a streamed HTTP response.
/// The stream ends when the server closes it; cancelling closes the request.
Stream<SseEvent> openEventStream(Uri url) async* {
  final client = http.Client();
  try {
    final request = http.Request('GET', url)
      ..headers['Accept'] = 'text/event-stream'
      ..headers['Cache-Control'] = 'no-cache';
    final response =
        await client.send(request).timeout(const Duration(seconds: 20));
    if (response.statusCode != 200) {
      throw SseOpenException(response.statusCode);
    }
    String? id;
    String? event;
    final data = <String>[];
    final lines = response.stream
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .timeout(const Duration(
            seconds: 40)); // the server writes at least every 10 s
    await for (final line in lines) {
      if (line.isEmpty) {
        if (data.isNotEmpty) {
          yield SseEvent(event ?? 'message', data.join('\n'), id);
        }
        event = null;
        data.clear();
        continue;
      }
      if (line.startsWith(':')) continue; // keep-alive comment
      final colon = line.indexOf(':');
      final field = colon < 0 ? line : line.substring(0, colon);
      var value = colon < 0 ? '' : line.substring(colon + 1);
      if (value.startsWith(' ')) value = value.substring(1);
      switch (field) {
        case 'event':
          event = value;
        case 'data':
          data.add(value);
        case 'id':
          id = value;
      }
    }
  } finally {
    client.close();
  }
}
