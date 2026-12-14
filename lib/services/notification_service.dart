import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';

import '../models/app_notification.dart';
import 'auth_api_service.dart';
import 'auth_service.dart';
import 'sse/sse_client.dart';

/// Keeps the signed-in user's notifications and unread count current.
///
/// While someone is signed in, a Server-Sent Events stream stays open. The
/// server ends each stream after about 25 seconds and the service opens the
/// next one at once with a fresh ticket, so new notifications appear and the
/// badge updates without a refresh. Failures back off up to 30 seconds.
class NotificationService extends ChangeNotifier {
  NotificationService._();
  static final NotificationService instance = NotificationService._();

  final List<AppNotification> _items = [];
  List<AppNotification> get items => List.unmodifiable(_items);

  int _unread = 0;
  int get unreadCount => _unread;

  bool _loading = false;
  bool get loading => _loading;
  bool _loadingMore = false;
  bool get loadingMore => _loadingMore;
  bool _hasMore = false;
  bool get hasMore => _hasMore;
  String? _error;
  String? get error => _error;

  /// Every notification that arrives live while the app is open.
  final _incoming = StreamController<AppNotification>.broadcast();
  Stream<AppNotification> get incoming => _incoming.stream;

  int? _userId;
  int _generation = 0;
  int _failures = 0;
  StreamSubscription<dynamic>? _stream;
  Timer? _retry;

  int get _lastId => _items.isEmpty ? 0 : _items.map((n) => n.id).reduce(max);

  /// Start following sign-in and sign-out.
  void bindToAuth() {
    AuthService.instance.addListener(_syncUser);
    _syncUser();
  }

  void _syncUser() {
    final user = AuthService.instance.currentUser;
    // The server refuses notifications until a temporary password is replaced.
    final userId = user == null || user.mustChangePassword ? null : user.id;
    if (userId == _userId) return;
    _stop();
    _userId = userId;
    _items.clear();
    _unread = 0;
    _error = null;
    _hasMore = false;
    notifyListeners();
    if (userId != null) _start();
  }

  Future<void> _start() async {
    final generation = _generation;
    await refresh();
    if (generation == _generation) _connect(generation);
  }

  void _stop() {
    _generation++;
    _retry?.cancel();
    _stream?.cancel();
    _stream = null;
  }

  Future<void> refresh() async {
    if (_userId == null) return;
    final generation = _generation;
    _loading = true;
    notifyListeners();
    try {
      final page = await AuthApiService.instance.fetchNotifications();
      if (generation != _generation) return;
      _items
        ..clear()
        ..addAll(page.items);
      _unread = page.unread;
      _hasMore = page.hasMore;
      _error = null;
    } on AuthApiException catch (e) {
      if (generation == _generation) _error = e.message;
    } finally {
      if (generation == _generation) {
        _loading = false;
        notifyListeners();
      }
    }
  }

  Future<void> loadMore() async {
    if (_loadingMore || !_hasMore || _items.isEmpty) return;
    final generation = _generation;
    _loadingMore = true;
    notifyListeners();
    try {
      final page = await AuthApiService.instance
          .fetchNotifications(before: _items.last.id);
      if (generation != _generation) return;
      final known = _items.map((n) => n.id).toSet();
      _items.addAll(page.items.where((n) => !known.contains(n.id)));
      _hasMore = page.hasMore;
      _unread = page.unread;
    } on AuthApiException catch (e) {
      if (generation == _generation) _error = e.message;
    } finally {
      if (generation == _generation) {
        _loadingMore = false;
        notifyListeners();
      }
    }
  }

  /// Marks one notification read or unread, updating the screen first.
  Future<void> setRead(AppNotification notification, bool read) async {
    final index = _items.indexWhere((n) => n.id == notification.id);
    if (index < 0 || _items[index].isRead == read) return;
    _items[index] = _items[index].copyWith(isRead: read);
    _unread = max(0, _unread + (read ? -1 : 1));
    notifyListeners();
    try {
      _unread = await AuthApiService.instance
          .setNotificationRead(notification.id, read);
    } on AuthApiException {
      final i = _items.indexWhere((n) => n.id == notification.id);
      if (i >= 0) _items[i] = _items[i].copyWith(isRead: !read);
      _unread = max(0, _unread + (read ? 1 : -1));
      rethrow;
    } finally {
      notifyListeners();
    }
  }

  Future<void> markAllRead() async {
    final before = List<AppNotification>.of(_items);
    final unreadBefore = _unread;
    for (var i = 0; i < _items.length; i++) {
      _items[i] = _items[i].copyWith(isRead: true);
    }
    _unread = 0;
    notifyListeners();
    try {
      await AuthApiService.instance.markAllNotificationsRead();
    } on AuthApiException {
      _items
        ..clear()
        ..addAll(before);
      _unread = unreadBefore;
      notifyListeners();
      rethrow;
    }
  }

  Future<void> _connect(int generation) async {
    if (generation != _generation || _userId == null) return;
    final opened = DateTime.now();
    try {
      final url =
          await AuthApiService.instance.notificationStreamUri(afterId: _lastId);
      if (generation != _generation) return;
      _stream = openEventStream(url).listen(
        (event) => _onEvent(event.event, event.data),
        onError: (Object _) => _reconnect(generation, opened),
        onDone: () => _reconnect(generation, opened),
        cancelOnError: true,
      );
    } catch (e) {
      debugPrint('Notification stream unavailable: $e');
      _reconnect(generation, opened);
    }
  }

  void _reconnect(int generation, DateTime opened) {
    if (generation != _generation) return;
    _stream = null;
    // A stream that stayed open was a normal server-side close: reopen now.
    final healthy =
        DateTime.now().difference(opened) > const Duration(seconds: 5);
    _failures = healthy ? 0 : _failures + 1;
    final delay = _failures == 0
        ? const Duration(milliseconds: 300)
        : Duration(seconds: min(30, 1 << min(_failures, 5)));
    _retry?.cancel();
    _retry = Timer(delay, () => _connect(generation));
  }

  @visibleForTesting
  void handleEvent(String event, String data) => _onEvent(event, data);

  void _onEvent(String event, String data) {
    final Map<String, dynamic> body;
    try {
      body = jsonDecode(data) as Map<String, dynamic>;
    } on FormatException {
      return;
    }
    if (event == 'unread') {
      _unread = (body['unread_count'] as num?)?.toInt() ?? _unread;
      notifyListeners();
    } else if (event == 'notification') {
      final notification = AppNotification.fromJson(body);
      if (_items.any((n) => n.id == notification.id)) return;
      _items.insert(0, notification);
      notifyListeners();
      if (!notification.isRead) _incoming.add(notification);
    }
  }
}
