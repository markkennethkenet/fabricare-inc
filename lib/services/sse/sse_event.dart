/// One Server-Sent Event: its `event:` name, `data:` text and `id:`.
class SseEvent {
  final String event;
  final String data;
  final String? id;
  const SseEvent(this.event, this.data, this.id);
}

/// The stream could not be opened (for example an expired ticket: 401).
class SseOpenException implements Exception {
  final int statusCode;
  const SseOpenException(this.statusCode);

  @override
  String toString() => 'Event stream refused ($statusCode)';
}
