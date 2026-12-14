class User {
  final int id;
  final String fullName;
  final String email;
  final String phone;
  final String location;
  final DateTime createdAt;

  /// 'admin' or 'user'. Older servers send no role, which means a regular user.
  final String role;

  /// False until an email sign-up enters its verification code.
  final bool emailVerified;

  /// True while the account still uses an administrator's temporary password.
  final bool mustChangePassword;

  const User({
    required this.id,
    required this.fullName,
    required this.email,
    this.phone = '',
    this.location = '',
    required this.createdAt,
    this.role = 'user',
    this.emailVerified = true,
    this.mustChangePassword = false,
  });

  bool get isAdmin => role == 'admin';

  String get initials {
    final parts = fullName.trim().split(' ');
    if (parts.length >= 2) {
      return '${parts.first[0]}${parts.last[0]}'.toUpperCase();
    }
    if (parts.first.isNotEmpty) return parts.first[0].toUpperCase();
    return '?';
  }

  factory User.fromMap(Map<String, Object?> map) {
    return User(
      id: map['id'] as int,
      fullName: map['full_name'] as String,
      email: map['email'] as String,
      phone: (map['phone'] as String?) ?? '',
      location: (map['location'] as String?) ?? '',
      createdAt: DateTime.fromMillisecondsSinceEpoch(map['created_at'] as int),
      role: (map['role'] as String?) ?? 'user',
    );
  }

  factory User.fromJson(Map<String, dynamic> json) {
    final createdAtRaw = json['created_at'];
    final createdAt = createdAtRaw is int
        ? DateTime.fromMillisecondsSinceEpoch(createdAtRaw)
        : DateTime.parse(createdAtRaw as String);

    return User(
      id: json['id'] as int,
      fullName: json['full_name'] as String,
      email: json['email'] as String,
      phone: (json['phone'] as String?) ?? '',
      location: (json['location'] as String?) ?? '',
      createdAt: createdAt,
      role: (json['role'] as String?) ?? 'user',
      emailVerified: json['email_verified'] != false,
      mustChangePassword: json['must_change_password'] == true,
    );
  }

  Map<String, Object?> toMap({String? passwordHash}) {
    return {
      if (id != 0) 'id': id,
      'full_name': fullName,
      'email': email.toLowerCase().trim(),
      if (passwordHash != null) 'password_hash': passwordHash,
      'phone': phone,
      'location': location,
      'created_at': createdAt.millisecondsSinceEpoch,
      'role': role,
    };
  }

  User copyWith({
    int? id,
    String? fullName,
    String? email,
    String? phone,
    String? location,
    DateTime? createdAt,
    String? role,
    bool? emailVerified,
    bool? mustChangePassword,
  }) {
    return User(
      id: id ?? this.id,
      fullName: fullName ?? this.fullName,
      email: email ?? this.email,
      phone: phone ?? this.phone,
      location: location ?? this.location,
      createdAt: createdAt ?? this.createdAt,
      role: role ?? this.role,
      emailVerified: emailVerified ?? this.emailVerified,
      mustChangePassword: mustChangePassword ?? this.mustChangePassword,
    );
  }
}
