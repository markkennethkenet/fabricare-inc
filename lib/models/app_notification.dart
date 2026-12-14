import 'package:flutter/material.dart';

/// One in-app notification from the server (/notifications).
class AppNotification {
  final int id;
  final String type;
  final String title;
  final String body;
  final int? activityLogId;
  final bool isRead;
  final DateTime createdAt;

  const AppNotification({
    required this.id,
    required this.type,
    required this.title,
    required this.body,
    required this.activityLogId,
    required this.isRead,
    required this.createdAt,
  });

  factory AppNotification.fromJson(Map<String, dynamic> json) {
    return AppNotification(
      id: (json['id'] as num).toInt(),
      type: (json['type'] as String?) ?? 'general',
      title: (json['title'] as String?) ?? '',
      body: (json['body'] as String?) ?? '',
      activityLogId: (json['activity_log_id'] as num?)?.toInt(),
      isRead: json['is_read'] == true,
      createdAt: DateTime.fromMillisecondsSinceEpoch(
          (json['created_at'] as num).toInt()),
    );
  }

  AppNotification copyWith({bool? isRead}) => AppNotification(
        id: id,
        type: type,
        title: title,
        body: body,
        activityLogId: activityLogId,
        isRead: isRead ?? this.isRead,
        createdAt: createdAt,
      );

  IconData get icon => switch (type) {
        'welcome' => Icons.waving_hand_outlined,
        'security' => Icons.shield_outlined,
        'security_alert' => Icons.gpp_maybe_outlined,
        'new_user' => Icons.person_add_alt_outlined,
        'care_reminder' => Icons.alarm_outlined,
        'account' => Icons.manage_accounts_outlined,
        _ => Icons.notifications_none_rounded,
      };
}
