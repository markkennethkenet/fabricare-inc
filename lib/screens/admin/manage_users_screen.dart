import 'dart:async';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../models/managed_user.dart';
import '../../services/auth_api_service.dart';
import '../../theme/app_theme.dart';
import '../auth/auth_widgets.dart';

/// Administrators: see every account, add one (a temporary password is
/// emailed automatically) and resend a temporary password that hasn't been
/// replaced yet.
class ManageUsersScreen extends StatefulWidget {
  const ManageUsersScreen({super.key});

  @override
  State<ManageUsersScreen> createState() => _ManageUsersScreenState();
}

class _ManageUsersScreenState extends State<ManageUsersScreen> {
  final _search = TextEditingController();
  Timer? _debounce;
  List<ManagedUser> _users = const [];
  bool _loading = true;
  String? _error;
  int _request = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final request = ++_request;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final users =
          await AuthApiService.instance.fetchUsers(search: _search.text);
      if (mounted && request == _request) setState(() => _users = users);
    } on AuthApiException catch (e) {
      if (mounted && request == _request) setState(() => _error = e.message);
    } finally {
      if (mounted && request == _request) setState(() => _loading = false);
    }
  }

  void _toast(String message) => ScaffoldMessenger.of(context)
      .showSnackBar(SnackBar(content: Text(message)));

  Future<void> _addUser() async {
    final message = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => const _AddUserSheet(),
    );
    if (message == null || !mounted) return;
    _toast(message);
    _load();
  }

  Future<void> _resend(ManagedUser user) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: const Text('Send a new temporary password?'),
        content: Text(
            '${user.email} gets a new temporary password by email. The old one '
            'stops working and their devices are signed out.'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(dialog, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(dialog, true),
              child: const Text('Send')),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    try {
      _toast(await AuthApiService.instance.resendCredentials(user.id));
      _load();
    } on AuthApiException catch (e) {
      if (mounted) _toast(e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Manage users')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _addUser,
        icon: const Icon(Icons.person_add_alt_1_rounded),
        label: const Text('Add user'),
      ),
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
              child: TextField(
                controller: _search,
                onChanged: (_) {
                  _debounce?.cancel();
                  _debounce = Timer(const Duration(milliseconds: 400), _load);
                },
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.search_rounded),
                  hintText: 'Search name or email',
                ),
              ),
            ),
            Expanded(child: _body()),
          ],
        ),
      ),
    );
  }

  Widget _body() {
    if (_loading && _users.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null && _users.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(_error!,
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: AppColors.inkSoft)),
              const SizedBox(height: 14),
              FilledButton(onPressed: _load, child: const Text('Try again')),
            ],
          ),
        ),
      );
    }
    if (_users.isEmpty) {
      return const Center(
          child: Text('No accounts match.',
              style: TextStyle(color: AppColors.inkSoft)));
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 96),
        itemCount: _users.length,
        separatorBuilder: (_, __) => const SizedBox(height: 8),
        itemBuilder: (_, i) =>
            _UserTile(user: _users[i], onResend: () => _resend(_users[i])),
      ),
    );
  }
}

class _UserTile extends StatelessWidget {
  const _UserTile({required this.user, required this.onResend});

  final ManagedUser user;
  final VoidCallback onResend;

  static final _date = DateFormat('MMM d, yyyy');

  @override
  Widget build(BuildContext context) {
    final tags = <(String, Color)>[
      if (user.isAdmin) ('Admin', AppColors.coral),
      if (user.mustChangePassword)
        (
          user.temporaryPasswordExpired
              ? 'Temporary password expired'
              : 'Waiting for first sign-in',
          AppColors.mustard
        ),
      if (!user.emailVerified) ('Email not verified', AppColors.inkSoft),
    ];
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 12, 4, 12),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(user.fullName.isEmpty ? user.email : user.fullName,
                    style: const TextStyle(fontWeight: FontWeight.w700)),
                Text(user.email,
                    style: const TextStyle(
                        color: AppColors.inkSoft, fontSize: 13)),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final (label, color) in tags)
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 8, vertical: 3),
                        decoration: BoxDecoration(
                          color: color.withValues(alpha: 0.13),
                          borderRadius: BorderRadius.circular(20),
                        ),
                        child: Text(label,
                            style: TextStyle(
                                fontSize: 11.5,
                                fontWeight: FontWeight.w700,
                                color: color == AppColors.mustard
                                    ? const Color(0xFF7A5A12)
                                    : color)),
                      ),
                    Text('Joined ${_date.format(user.createdAt)}',
                        style: const TextStyle(
                            fontSize: 11.5, color: AppColors.inkSoft)),
                  ],
                ),
              ],
            ),
          ),
          if (user.mustChangePassword)
            IconButton(
              tooltip: 'Send a new temporary password',
              onPressed: onResend,
              icon: const Icon(Icons.forward_to_inbox_rounded),
            ),
        ],
      ),
    );
  }
}

class _AddUserSheet extends StatefulWidget {
  const _AddUserSheet();

  @override
  State<_AddUserSheet> createState() => _AddUserSheetState();
}

class _AddUserSheetState extends State<_AddUserSheet> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _email = TextEditingController();
  String _role = 'user';
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final message = await AuthApiService.instance.createUser(
          fullName: _name.text.trim(),
          email: _email.text.trim().toLowerCase(),
          role: _role);
      if (mounted) Navigator.of(context).pop(message);
    } on AuthApiException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
          20, 0, 20, 20 + MediaQuery.of(context).viewInsets.bottom),
      child: Form(
        key: _form,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text('Add a user',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
            const SizedBox(height: 4),
            const Text(
                "We'll email them a temporary password. They must change it "
                'the first time they sign in.',
                style: TextStyle(color: AppColors.inkSoft)),
            const SizedBox(height: 16),
            TextFormField(
              controller: _name,
              enabled: !_busy,
              autofocus: true,
              textCapitalization: TextCapitalization.words,
              textInputAction: TextInputAction.next,
              validator: (v) =>
                  (v ?? '').trim().isEmpty ? 'Enter their full name.' : null,
              decoration: const InputDecoration(
                  labelText: 'Full name',
                  prefixIcon: Icon(Icons.person_outline_rounded)),
            ),
            const SizedBox(height: 12),
            EmailField(controller: _email, enabled: !_busy),
            const SizedBox(height: 12),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(
                    value: 'user',
                    label: Text('Regular user'),
                    icon: Icon(Icons.person_outline_rounded)),
                ButtonSegment(
                    value: 'admin',
                    label: Text('Administrator'),
                    icon: Icon(Icons.admin_panel_settings_outlined)),
              ],
              selected: {_role},
              onSelectionChanged:
                  _busy ? null : (value) => setState(() => _role = value.first),
            ),
            const SizedBox(height: 18),
            BusyButton(
                label: 'Create and email password',
                busy: _busy,
                onPressed: _submit),
            if (_error != null) FormMessage(_error!),
          ],
        ),
      ),
    );
  }
}
