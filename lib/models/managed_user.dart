/// An account as an administrator sees it (GET /admin/users).
class ManagedUser {
  final int id;
  final String fullName;
  final String email;
  final String role;
  final bool emailVerified;
  final bool mustChangePassword;
  final DateTime? temporaryPasswordExpires;
  final DateTime createdAt;

  const ManagedUser({
    required this.id,
    required this.fullName,
    required this.email,
    required this.role,
    required this.emailVerified,
    required this.mustChangePassword,
    required this.temporaryPasswordExpires,
    required this.createdAt,
  });

  bool get isAdmin => role == 'admin';

  bool get temporaryPasswordExpired =>
      temporaryPasswordExpires != null &&
      temporaryPasswordExpires!.isBefore(DateTime.now());

  factory ManagedUser.fromJson(Map<String, dynamic> json) {
    final expires = json['temp_password_expires_at'] as num?;
    return ManagedUser(
      id: (json['id'] as num).toInt(),
      fullName: (json['full_name'] as String?) ?? '',
      email: (json['email'] as String?) ?? '',
      role: (json['role'] as String?) ?? 'user',
      emailVerified: json['email_verified'] != false,
      mustChangePassword: json['must_change_password'] == true,
      temporaryPasswordExpires: expires == null
          ? null
          : DateTime.fromMillisecondsSinceEpoch(expires.toInt()),
      createdAt: DateTime.fromMillisecondsSinceEpoch(
          (json['created_at'] as num).toInt()),
    );
  }
}
