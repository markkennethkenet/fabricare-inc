import 'package:flutter/material.dart';

import '../screens/notifications/notifications_screen.dart';
import '../services/notification_service.dart';
import '../theme/app_theme.dart';

/// Bell button whose badge shows the live unread count.
class NotificationBell extends StatelessWidget {
  const NotificationBell({super.key});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: NotificationService.instance,
      builder: (context, _) {
        final unread = NotificationService.instance.unreadCount;
        return IconButton.filledTonal(
          tooltip:
              unread == 0 ? 'Notifications' : 'Notifications, $unread unread',
          style: IconButton.styleFrom(
            backgroundColor: AppColors.surfaceMuted,
            foregroundColor: AppColors.ink,
          ),
          onPressed: () => Navigator.of(context).push<void>(
            MaterialPageRoute(builder: (_) => const NotificationsScreen()),
          ),
          icon: Badge(
            isLabelVisible: unread > 0,
            backgroundColor: AppColors.coral,
            label: Text(unread > 99 ? '99+' : '$unread'),
            child: Icon(unread > 0
                ? Icons.notifications_rounded
                : Icons.notifications_none_rounded),
          ),
        );
      },
    );
  }
}
