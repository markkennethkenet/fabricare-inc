import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../models/app_notification.dart';
import '../../services/auth_api_service.dart';
import '../../services/notification_service.dart';
import '../../theme/app_theme.dart';

/// The signed-in user's notifications. New ones appear at the top while the
/// screen is open; tapping one marks it read, and its menu toggles read/unread.
class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key});

  static Future<void> _guard(
      BuildContext context, Future<void> Function() action) async {
    try {
      await action();
    } on AuthApiException catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final service = NotificationService.instance;
    return ListenableBuilder(
      listenable: service,
      builder: (context, _) {
        final items = service.items;
        return Scaffold(
          appBar: AppBar(
            title: const Text('Notifications'),
            actions: [
              if (service.unreadCount > 0)
                TextButton(
                  onPressed: () => _guard(context, service.markAllRead),
                  child: const Text('Mark all read'),
                ),
            ],
          ),
          body: SafeArea(child: _body(context, service, items)),
        );
      },
    );
  }

  Widget _body(BuildContext context, NotificationService service,
      List<AppNotification> items) {
    if (service.loading && items.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (items.isEmpty) {
      return RefreshIndicator(
        onRefresh: service.refresh,
        child: ListView(
          children: [
            const SizedBox(height: 120),
            Icon(
                service.error == null
                    ? Icons.notifications_none_rounded
                    : Icons.cloud_off_rounded,
                size: 44,
                color: AppColors.inkSoft),
            const SizedBox(height: 12),
            Text(
              service.error ??
                  "You're all caught up. Account and security updates will appear here.",
              textAlign: TextAlign.center,
              style: const TextStyle(color: AppColors.inkSoft),
            ),
          ],
        ),
      );
    }
    return RefreshIndicator(
      onRefresh: service.refresh,
      child: ListView.separated(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
        itemCount: items.length + 1,
        separatorBuilder: (_, __) => const SizedBox(height: 8),
        itemBuilder: (context, i) {
          if (i == items.length) {
            if (!service.hasMore) return const SizedBox.shrink();
            return Center(
              child: service.loadingMore
                  ? const Padding(
                      padding: EdgeInsets.all(8),
                      child: CircularProgressIndicator())
                  : OutlinedButton(
                      onPressed: service.loadMore,
                      child: const Text('Load older')),
            );
          }
          final n = items[i];
          return _NotificationTile(
            notification: n,
            onTap: () => _guard(context, () => service.setRead(n, true)),
            onToggle: () =>
                _guard(context, () => service.setRead(n, !n.isRead)),
          );
        },
      ),
    );
  }
}

class _NotificationTile extends StatelessWidget {
  const _NotificationTile(
      {required this.notification,
      required this.onTap,
      required this.onToggle});

  final AppNotification notification;
  final VoidCallback onTap;
  final VoidCallback onToggle;

  static String _when(DateTime time) {
    final age = DateTime.now().difference(time);
    if (age.inMinutes < 1) return 'Just now';
    if (age.inHours < 1) return '${age.inMinutes} min ago';
    if (age.inDays < 1) return '${age.inHours} h ago';
    if (age.inDays < 7) return DateFormat('EEE h:mm a').format(time);
    return DateFormat('MMM d, yyyy').format(time);
  }

  @override
  Widget build(BuildContext context) {
    final n = notification;
    final unread = !n.isRead;
    return Material(
      color: unread ? AppColors.surface : AppColors.background,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(
            color: unread
                ? AppColors.coral.withValues(alpha: 0.35)
                : AppColors.border),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 4, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 36,
                height: 36,
                decoration: BoxDecoration(
                    color: AppColors.surfaceMuted,
                    borderRadius: BorderRadius.circular(10)),
                child: Icon(n.icon, size: 19, color: AppColors.ink),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        if (unread) ...[
                          Semantics(
                            label: 'Unread',
                            child: Container(
                              width: 8,
                              height: 8,
                              decoration: const BoxDecoration(
                                  color: AppColors.coral,
                                  shape: BoxShape.circle),
                            ),
                          ),
                          const SizedBox(width: 6),
                        ],
                        Expanded(
                          child: Text(n.title,
                              style: TextStyle(
                                  fontSize: 14,
                                  fontWeight: unread
                                      ? FontWeight.w800
                                      : FontWeight.w600)),
                        ),
                      ],
                    ),
                    if (n.body.isNotEmpty) ...[
                      const SizedBox(height: 3),
                      Text(n.body,
                          style: const TextStyle(
                              fontSize: 13, color: AppColors.inkSoft)),
                    ],
                    const SizedBox(height: 5),
                    Text(_when(n.createdAt),
                        style: const TextStyle(
                            fontSize: 11.5, color: AppColors.inkSoft)),
                  ],
                ),
              ),
              PopupMenuButton<String>(
                tooltip: 'More',
                icon: const Icon(Icons.more_vert_rounded,
                    size: 20, color: AppColors.inkSoft),
                onSelected: (_) => onToggle(),
                itemBuilder: (_) => [
                  PopupMenuItem(
                    value: 'toggle',
                    child: Text(unread ? 'Mark as read' : 'Mark as unread'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
