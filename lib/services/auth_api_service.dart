import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show debugPrint;
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../models/activity_log.dart';
import '../models/app_notification.dart';
import '../models/managed_user.dart';
import '../models/user.dart';
import 'api_config.dart';

class AuthApiException implements Exception {
  final String message;

  /// The account exists but its email is not verified yet ([email] says which).
  final bool verificationRequired;
  final String? email;

  /// Seconds to wait before asking for another code, when the server says so.
  final int? retryAfter;

  const AuthApiException(this.message,
      {this.verificationRequired = false, this.email, this.retryAfter});

  @override
  String toString() => message;
}

class AuthApiService {
  AuthApiService._();
  static final AuthApiService instance = AuthApiService._();

  static const _tokenKey = 'fabricare_auth_token';
  static const _requestTimeout = Duration(seconds: 30);

  Future<http.Response> _send(Future<http.Response> request) async {
    try {
      return await request.timeout(_requestTimeout);
    } on TimeoutException {
      throw const AuthApiException(
        'The account service took too long to respond. Please try again.',
      );
    } on http.ClientException {
      throw const AuthApiException(
        'Cannot connect to FabriCare. Check your connection and try again.',
      );
    }
  }

  String? _token;

  String? get token => _token;

  Future<void> loadStoredToken() async {
    final prefs = await SharedPreferences.getInstance();
    _token = prefs.getString(_tokenKey);
  }

  Future<void> _saveToken(String? token) async {
    _token = token;
    final prefs = await SharedPreferences.getInstance();
    if (token == null || token.isEmpty) {
      await prefs.remove(_tokenKey);
    } else {
      await prefs.setString(_tokenKey, token);
    }
  }

  Map<String, String> _headers({bool withAuth = false}) {
    final headers = <String, String>{'Content-Type': 'application/json'};
    if (withAuth && _token != null && _token!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $_token';
    }
    return headers;
  }

  /// Exchanges a Google ID token for a FabriCare session. The server creates
  /// the account on first sign-in, named after the Google profile.
  Future<({User user, String? picture})> signInWithGoogle(
      String idToken) async {
    final response = await _send(http.post(
      Uri.parse('${ApiConfig.baseUrl}/auth/google'),
      headers: _headers(),
      body: jsonEncode({'id_token': idToken}),
    ));
    final user = await _parseAuthResponse(response);
    final body = jsonDecode(response.body) as Map<String, dynamic>;
    return (user: user, picture: body['picture'] as String?);
  }

  Future<({User user, int? expiresAt})> signInForDemo(String code) async {
    final response = await _send(http.post(
      Uri.parse('${ApiConfig.baseUrl}/auth/demo'),
      headers: _headers(),
      body: jsonEncode({'code': code}),
    ));
    if (response.statusCode != 200) {
      throw AuthApiException(_errorMessage(response));
    }
    final body = jsonDecode(response.body) as Map<String, dynamic>;
    final expiresAt = body['expires_at'];
    if (!body.containsKey('expires_at') || (expiresAt != null && expiresAt is! int)) {
      throw const AuthApiException('The demo expiry could not be verified.');
    }
    return (user: await _parseAuthResponse(response), expiresAt: expiresAt as int?);
  }

  Future<User?> fetchCurrentUser() async {
    if (_token == null || _token!.isEmpty) return null;

    final response = await http.get(
      Uri.parse('${ApiConfig.baseUrl}/auth/me'),
      headers: _headers(withAuth: true),
    );

    if (response.statusCode == 401) {
      await _saveToken(null);
      return null;
    }

    if (response.statusCode != 200) {
      throw AuthApiException(_errorMessage(response));
    }

    final body = jsonDecode(response.body) as Map<String, dynamic>;
    return User.fromJson(body['user'] as Map<String, dynamic>);
  }

  Future<void> logout() async {
    if (_token != null) {
      try {
        await http.post(
          Uri.parse('${ApiConfig.baseUrl}/auth/logout'),
          headers: _headers(withAuth: true),
        );
      } catch (_) {}
    }
    await _saveToken(null);
  }

  Future<User> updateProfile({
    required String fullName,
    required String email,
    String? phone,
    String? location,
  }) async {
    final response = await http.put(
      Uri.parse('${ApiConfig.baseUrl}/auth/profile'),
      headers: _headers(withAuth: true),
      body: jsonEncode({
        'full_name': fullName,
        'email': email,
        'phone': phone ?? '',
        'location': location ?? '',
      }),
    );

    if (response.statusCode != 200) {
      throw AuthApiException(_errorMessage(response));
    }

    final body = jsonDecode(response.body) as Map<String, dynamic>;
    return User.fromJson(body['user'] as Map<String, dynamic>);
  }

  /// Administrators only: one page of the audit trail, newest first.
  Future<ActivityLogPage> fetchActivityLogs({
    String search = '',
    String? action,
    String? module,
    String? status,
    String? role,
    DateTime? from,
    DateTime? to,
    int limit = 50,
    int offset = 0,
  }) async {
    final query = <String, String>{
      if (search.trim().isNotEmpty) 'q': search.trim(),
      if (action != null) 'action': action,
      if (module != null) 'module': module,
      if (status != null) 'status': status,
      if (role != null) 'role': role,
      if (from != null) 'from': '${from.millisecondsSinceEpoch}',
      if (to != null) 'to': '${to.millisecondsSinceEpoch}',
      'limit': '$limit',
      'offset': '$offset',
    };
    final response = await _send(http.get(
      Uri.parse('${ApiConfig.baseUrl}/admin/activity-logs')
          .replace(queryParameters: query),
      headers: _headers(withAuth: true),
    ));
    if (response.statusCode != 200) {
      throw AuthApiException(_errorMessage(response));
    }
    return ActivityLogPage.fromJson(
        jsonDecode(response.body) as Map<String, dynamic>);
  }

  Map<String, dynamic> _json(http.Response response, {Set<int> ok = const {200}}) {
    if (!ok.contains(response.statusCode)) throw _exception(response);
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  AuthApiException _exception(http.Response response) {
    Map<String, dynamic> body = const {};
    try {
      body = jsonDecode(response.body) as Map<String, dynamic>;
    } catch (_) {}
    return AuthApiException(
      _errorMessage(response),
      verificationRequired: body['verification_required'] == true,
      email: body['email'] as String?,
      retryAfter: (body['retry_after'] as num?)?.toInt(),
    );
  }

  Future<http.Response> _post(String path, Map<String, Object?> body,
          {bool withAuth = false}) =>
      _send(http.post(Uri.parse('${ApiConfig.baseUrl}$path'),
          headers: _headers(withAuth: withAuth), body: jsonEncode(body)));

  Future<User> signInWithEmail(String email, String password) async {
    final response =
        await _post('/auth/login', {'email': email, 'password': password});
    if (response.statusCode != 200) throw _exception(response);
    return _parseAuthResponse(response);
  }

  /// Creates an unverified account and emails a code. Returns the server's
  /// message; [emailSent] is false when the code could not be sent yet.
  Future<({String message, bool emailSent})> register(
      {required String fullName,
      required String email,
      required String password}) async {
    final body = _json(
        await _post('/auth/register',
            {'full_name': fullName, 'email': email, 'password': password}),
        ok: const {201});
    return (
      message: (body['message'] as String?) ?? 'Check your email for a code.',
      emailSent: body['email_sent'] != false,
    );
  }

  /// Checks the emailed code; a correct one signs the user in.
  Future<User> verifyEmail(String email, String code) async {
    final response =
        await _post('/auth/verify-email', {'email': email, 'code': code});
    if (response.statusCode != 200) throw _exception(response);
    return _parseAuthResponse(response);
  }

  Future<String> resendVerification(String email) async =>
      _json(await _post('/auth/resend-verification', {'email': email}))[
          'message'] as String;

  Future<String> forgotPassword(String email) async =>
      _json(await _post('/auth/forgot-password', {'email': email}))['message']
          as String;

  Future<String> resetPassword(
          {required String email,
          required String code,
          required String newPassword}) async =>
      _json(await _post('/auth/reset-password',
          {'email': email, 'code': code, 'new_password': newPassword}))[
          'message'] as String;

  Future<User> changePassword(String currentPassword, String newPassword) async {
    final body = _json(await _send(http.put(
      Uri.parse('${ApiConfig.baseUrl}/auth/password'),
      headers: _headers(withAuth: true),
      body: jsonEncode(
          {'current_password': currentPassword, 'new_password': newPassword}),
    )));
    return User.fromJson(body['user'] as Map<String, dynamic>);
  }

  /// Administrators only.
  Future<List<ManagedUser>> fetchUsers({String search = ''}) async {
    final body = _json(await _send(http.get(
      Uri.parse('${ApiConfig.baseUrl}/admin/users').replace(queryParameters: {
        if (search.trim().isNotEmpty) 'q': search.trim(),
      }),
      headers: _headers(withAuth: true),
    )));
    return (body['users'] as List<dynamic>)
        .map((e) => ManagedUser.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  /// Administrators only: creates an account and emails a temporary password.
  Future<String> createUser(
          {required String fullName,
          required String email,
          required String role}) async =>
      _json(
          await _post('/admin/users',
              {'full_name': fullName, 'email': email, 'role': role},
              withAuth: true),
          ok: const {201})['message'] as String;

  Future<String> resendCredentials(int userId) async => _json(await _post(
          '/admin/users/$userId/resend-credentials', const {},
          withAuth: true))['message'] as String;

  /// The signed-in user's notifications, newest first. [before] pages back by id.
  Future<({List<AppNotification> items, int unread, bool hasMore})>
      fetchNotifications({int? before, int limit = 30}) async {
    final body = _json(await _send(http.get(
      Uri.parse('${ApiConfig.baseUrl}/notifications').replace(queryParameters: {
        'limit': '$limit',
        if (before != null) 'before': '$before',
      }),
      headers: _headers(withAuth: true),
    )));
    return (
      items: (body['notifications'] as List<dynamic>)
          .map((e) => AppNotification.fromJson(e as Map<String, dynamic>))
          .toList(),
      unread: (body['unread_count'] as num).toInt(),
      hasMore: body['has_more'] == true,
    );
  }

  /// Marks one notification read or unread; returns the new unread count.
  Future<int> setNotificationRead(int id, bool read) async {
    final body = _json(await _send(http.patch(
      Uri.parse('${ApiConfig.baseUrl}/notifications/$id'),
      headers: _headers(withAuth: true),
      body: jsonEncode({'read': read}),
    )));
    return (body['unread_count'] as num).toInt();
  }

  Future<void> markAllNotificationsRead() async {
    _json(await _send(http.post(
      Uri.parse('${ApiConfig.baseUrl}/notifications/read-all'),
      headers: _headers(withAuth: true),
    )));
  }

  /// URL of the live notification stream, with a one-minute ticket in place
  /// of the session token (browsers cannot send headers with EventSource).
  Future<Uri> notificationStreamUri({required int afterId}) async {
    final body = _json(await _send(http.post(
      Uri.parse('${ApiConfig.baseUrl}/notifications/stream-ticket'),
      headers: _headers(withAuth: true),
    )));
    return Uri.parse('${ApiConfig.baseUrl}/notifications/stream').replace(
        queryParameters: {
          'ticket': body['ticket'] as String,
          'after': '$afterId'
        });
  }

  /// Sends the session with a scan, so the activity log shows who made it.
  Map<String, String> get sessionHeader => _token == null || _token!.isEmpty
      ? const {}
      : {'Authorization': 'Bearer $_token'};

  /// Records deleted scans in the activity log. Scans live on this device, so
  /// the deletion has already happened; being offline must not report an error.
  Future<void> reportScansDeleted(int count,
      {String? fabricType, bool cleared = false}) async {
    if (count < 1 || sessionHeader.isEmpty) return;
    try {
      _json(await _post(
          '/scans/deleted',
          {
            'count': count,
            if (fabricType != null) 'fabric_type': fabricType,
            if (cleared) 'cleared': true,
          },
          withAuth: true));
    } catch (_) {
      debugPrint('The scan deletion could not be added to the activity log.');
    }
  }

  Future<User> _parseAuthResponse(http.Response response) async {
    if (response.statusCode != 200 && response.statusCode != 201) {
      throw AuthApiException(_errorMessage(response));
    }

    final body = jsonDecode(response.body) as Map<String, dynamic>;
    final token = body['token'] as String?;
    if (token == null || token.isEmpty) {
      throw const AuthApiException('Server did not return an auth token.');
    }
    await _saveToken(token);
    return User.fromJson(body['user'] as Map<String, dynamic>);
  }

  String _errorMessage(http.Response response) {
    try {
      final body = jsonDecode(response.body) as Map<String, dynamic>;
      return body['error'] as String? ??
          'Request failed (${response.statusCode})';
    } catch (_) {
      return 'Request failed (${response.statusCode})';
    }
  }
}
