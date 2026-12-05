/// One row of the server's audit trail (GET /admin/activity-logs).
class ActivityLogEntry {
  final int id;
  final int? userId;
  final String userName;
  final String userEmail;
  final String userRole;
  final String action;
  final String module;
  final String description;
  final String status;
  final DateTime createdAt;

  const ActivityLogEntry({
    required this.id,
    required this.userId,
    required this.userName,
    required this.userEmail,
    required this.userRole,
    required this.action,
    required this.module,
    required this.description,
    required this.status,
    required this.createdAt,
  });

  bool get failed => status != 'success';

  String get actionLabel => labelFor(action);

  /// 'change_password' -> 'Change password'.
  static String labelFor(String action) {
    final words = action.replaceAll('_', ' ').trim();
    return words.isEmpty
        ? 'Activity'
        : words[0].toUpperCase() + words.substring(1);
  }

  String get who {
    if (userName.trim().isNotEmpty) return userName;
    if (userEmail.trim().isNotEmpty) return userEmail;
    return 'Unknown user';
  }

  factory ActivityLogEntry.fromJson(Map<String, dynamic> json) {
    return ActivityLogEntry(
      id: (json['id'] as num).toInt(),
      userId: (json['user_id'] as num?)?.toInt(),
      userName: (json['user_name'] as String?) ?? '',
      userEmail: (json['user_email'] as String?) ?? '',
      userRole: (json['user_role'] as String?) ?? '',
      action: (json['action'] as String?) ?? '',
      module: (json['module'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'success',
      createdAt: DateTime.fromMillisecondsSinceEpoch(
          (json['created_at'] as num).toInt()),
    );
  }
}

class ActivityLogPage {
  final List<ActivityLogEntry> logs;
  final int total;
  final List<String> actions;
  final List<String> modules;

  const ActivityLogPage({
    required this.logs,
    required this.total,
    required this.actions,
    required this.modules,
  });

  factory ActivityLogPage.fromJson(Map<String, dynamic> json) {
    List<String> strings(Object? value) =>
        (value as List<dynamic>? ?? const []).whereType<String>().toList();
    return ActivityLogPage(
      logs: (json['logs'] as List<dynamic>)
          .map((e) => ActivityLogEntry.fromJson(e as Map<String, dynamic>))
          .toList(),
      total: (json['total'] as num).toInt(),
      actions: strings(json['actions']),
      modules: strings(json['modules']),
    );
  }
}
