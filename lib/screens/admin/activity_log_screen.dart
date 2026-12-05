import 'dart:async';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../models/activity_log.dart';
import '../../services/auth_api_service.dart';
import '../../theme/app_theme.dart';

/// Administrators' view of the audit trail: search, filter and page through
/// every recorded activity. The server enforces the admin role; this screen
/// only shows the reason when it refuses.
class ActivityLogScreen extends StatefulWidget {
  const ActivityLogScreen({super.key});

  @override
  State<ActivityLogScreen> createState() => _ActivityLogScreenState();
}

class _ActivityLogScreenState extends State<ActivityLogScreen> {
  static const _pageSize = 50;
  static final _time = DateFormat('MMM d, yyyy  h:mm a');
  static final _day = DateFormat('MMM d');

  final _search = TextEditingController();
  Timer? _debounce;

  String? _module;
  String? _action;
  String? _status;
  DateTimeRange? _range;

  final List<ActivityLogEntry> _logs = [];
  List<String> _modules = const [];
  List<String> _actions = const [];
  int _total = 0;
  bool _loading = true;
  bool _loadingMore = false;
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

  Future<void> _load({bool more = false}) async {
    final request = ++_request;
    setState(() {
      if (more) {
        _loadingMore = true;
      } else {
        _loading = true;
        _error = null;
      }
    });
    try {
      final page = await AuthApiService.instance.fetchActivityLogs(
        search: _search.text,
        module: _module,
        action: _action,
        status: _status,
        from: _range?.start,
        // Include the whole last day of the range.
        to: _range?.end.add(const Duration(days: 1, milliseconds: -1)),
        limit: _pageSize,
        offset: more ? _logs.length : 0,
      );
      if (!mounted || request != _request) return;
      setState(() {
        if (!more) _logs.clear();
        _logs.addAll(page.logs);
        _total = page.total;
        _modules = page.modules;
        _actions = page.actions;
      });
    } on AuthApiException catch (e) {
      if (!mounted || request != _request) return;
      if (more) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      } else {
        setState(() => _error = e.message);
      }
    } finally {
      if (mounted && request == _request) {
        setState(() {
          _loading = false;
          _loadingMore = false;
        });
      }
    }
  }

  void _onSearchChanged(String _) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 400), _load);
  }

  Future<void> _pickRange() async {
    final now = DateTime.now();
    final picked = await showDateRangePicker(
      context: context,
      firstDate: DateTime(now.year - 3),
      lastDate: now,
      initialDateRange: _range,
    );
    if (picked == null) return;
    setState(() => _range = picked);
    _load();
  }

  bool get _hasFilters =>
      _module != null ||
      _action != null ||
      _status != null ||
      _range != null ||
      _search.text.isNotEmpty;

  void _clearFilters() {
    _search.clear();
    setState(() {
      _module = null;
      _action = null;
      _status = null;
      _range = null;
    });
    _load();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Activity log'),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            onPressed: _loading ? null : _load,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
              child: TextField(
                controller: _search,
                onChanged: _onSearchChanged,
                textInputAction: TextInputAction.search,
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.search_rounded),
                  hintText: 'Search name, email, action or description',
                ),
              ),
            ),
            SizedBox(
              height: 48,
              child: ListView(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.symmetric(horizontal: 16),
                children: [
                  _FilterMenu(
                    label: 'Module',
                    value: _module,
                    options: _modules,
                    onChanged: (v) {
                      setState(() => _module = v);
                      _load();
                    },
                  ),
                  _FilterMenu(
                    label: 'Action',
                    value: _action,
                    options: _actions,
                    display: ActivityLogEntry.labelFor,
                    onChanged: (v) {
                      setState(() => _action = v);
                      _load();
                    },
                  ),
                  _FilterMenu(
                    label: 'Status',
                    value: _status,
                    options: const ['success', 'failed'],
                    display: (v) => v == 'success' ? 'Success' : 'Failed',
                    onChanged: (v) {
                      setState(() => _status = v);
                      _load();
                    },
                  ),
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: FilterChip(
                      avatar: const Icon(Icons.date_range_rounded, size: 16),
                      label: Text(_range == null
                          ? 'Any date'
                          : '${_day.format(_range!.start)} – ${_day.format(_range!.end)}'),
                      selected: _range != null,
                      onSelected: (_) => _pickRange(),
                    ),
                  ),
                  if (_hasFilters)
                    TextButton(
                        onPressed: _clearFilters, child: const Text('Clear')),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(child: _body()),
          ],
        ),
      ),
    );
  }

  Widget _body() {
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_error != null) {
      return _Message(
        icon: Icons.lock_outline_rounded,
        text: _error!,
        action: FilledButton(onPressed: _load, child: const Text('Try again')),
      );
    }
    if (_logs.isEmpty) {
      return _Message(
        icon: Icons.manage_search_rounded,
        text: _hasFilters
            ? 'No activity matches these filters.'
            : 'No activity has been recorded yet.',
      );
    }
    final hasMore = _logs.length < _total;
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
        itemCount: _logs.length + 2,
        separatorBuilder: (_, __) => const SizedBox(height: 8),
        itemBuilder: (context, i) {
          if (i == 0) {
            return Text('$_total ${_total == 1 ? 'entry' : 'entries'}',
                style: const TextStyle(
                    color: AppColors.inkSoft, fontWeight: FontWeight.w600));
          }
          if (i == _logs.length + 1) {
            if (!hasMore) return const SizedBox.shrink();
            return Center(
              child: _loadingMore
                  ? const Padding(
                      padding: EdgeInsets.all(8),
                      child: CircularProgressIndicator())
                  : OutlinedButton(
                      onPressed: () => _load(more: true),
                      child: const Text('Load more')),
            );
          }
          return _LogTile(entry: _logs[i - 1], time: _time);
        },
      ),
    );
  }
}

class _LogTile extends StatelessWidget {
  const _LogTile({required this.entry, required this.time});

  final ActivityLogEntry entry;
  final DateFormat time;

  @override
  Widget build(BuildContext context) {
    final color = entry.failed ? AppColors.danger : AppColors.sage;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(entry.failed ? Icons.error_outline_rounded : Icons.check_circle_outline_rounded,
              color: color, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(entry.actionLabel,
                          style: const TextStyle(
                              fontWeight: FontWeight.w700, fontSize: 14)),
                    ),
                    Text(entry.module,
                        style: const TextStyle(
                            color: AppColors.inkSoft, fontSize: 11.5)),
                  ],
                ),
                if (entry.description.isNotEmpty) ...[
                  const SizedBox(height: 3),
                  Text(entry.description, style: const TextStyle(fontSize: 13)),
                ],
                const SizedBox(height: 6),
                Text(
                  [
                    entry.who,
                    if (entry.userRole.isNotEmpty) entry.userRole,
                    if (entry.userId != null) 'ID ${entry.userId}',
                  ].join(' · '),
                  style: const TextStyle(color: AppColors.inkSoft, fontSize: 12),
                ),
                Text(
                  '${time.format(entry.createdAt)} · ${entry.failed ? 'Failed' : 'Success'}',
                  style: TextStyle(color: color, fontSize: 11.5),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _FilterMenu extends StatelessWidget {
  const _FilterMenu({
    required this.label,
    required this.value,
    required this.options,
    required this.onChanged,
    this.display,
  });

  final String label;
  final String? value;
  final List<String> options;
  final ValueChanged<String?> onChanged;
  final String Function(String)? display;

  @override
  Widget build(BuildContext context) {
    final show = display ?? (String v) => v;
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: PopupMenuButton<String>(
        tooltip: 'Filter by ${label.toLowerCase()}',
        onSelected: (v) => onChanged(v.isEmpty ? null : v),
        itemBuilder: (_) => [
          PopupMenuItem(value: '', child: Text('Any ${label.toLowerCase()}')),
          for (final option in options)
            PopupMenuItem(value: option, child: Text(show(option))),
        ],
        child: Chip(
          avatar: const Icon(Icons.filter_list_rounded, size: 16),
          label: Text(value == null ? label : show(value!)),
          backgroundColor: value == null ? null : AppColors.surfaceMuted,
        ),
      ),
    );
  }
}

class _Message extends StatelessWidget {
  const _Message({required this.icon, required this.text, this.action});

  final IconData icon;
  final String text;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 40, color: AppColors.inkSoft),
            const SizedBox(height: 12),
            Text(text,
                textAlign: TextAlign.center,
                style: const TextStyle(color: AppColors.inkSoft)),
            if (action != null) ...[const SizedBox(height: 16), action!],
          ],
        ),
      ),
    );
  }
}
