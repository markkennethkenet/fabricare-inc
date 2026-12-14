import 'package:flutter/material.dart';

import '../../theme/app_theme.dart';

/// Same rules as the server (auth_routes.password_problem), checked early so
/// the form can say what's wrong before sending.
String? passwordProblem(String? value) {
  final password = value ?? '';
  if (password.length < 8) return 'Use at least 8 characters.';
  if (password.length > 128) return 'Use 128 characters or fewer.';
  if (!RegExp(r'[A-Za-z]').hasMatch(password) ||
      !RegExp(r'\d').hasMatch(password)) {
    return 'Use at least one letter and one number.';
  }
  return null;
}

String? emailProblem(String? value) {
  final email = (value ?? '').trim();
  if (email.isEmpty) return 'Enter your email.';
  if (!RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch(email)) {
    return 'Enter a valid email address.';
  }
  return null;
}

/// Branded page used by every sign-in, sign-up and password screen.
class AuthPage extends StatelessWidget {
  const AuthPage({
    super.key,
    required this.title,
    required this.subtitle,
    required this.child,
    this.showBack = true,
    this.actions = const [],
  });

  final String title;
  final String subtitle;
  final Widget child;
  final bool showBack;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final canPop = showBack && Navigator.of(context).canPop();
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      if (canPop)
                        IconButton(
                          tooltip: 'Back',
                          onPressed: () => Navigator.of(context).maybePop(),
                          icon: const Icon(Icons.arrow_back_rounded),
                        ),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(12),
                        child: Image.asset('assets/images/fabricare-icon.png',
                            width: 40, height: 40),
                      ),
                      const SizedBox(width: 10),
                      const Text.rich(TextSpan(children: [
                        TextSpan(
                            text: 'Fabri',
                            style: TextStyle(
                                fontWeight: FontWeight.w800, fontSize: 22)),
                        TextSpan(
                            text: 'Care',
                            style: TextStyle(
                                fontWeight: FontWeight.w800,
                                fontSize: 22,
                                color: AppColors.coral)),
                      ])),
                      const Spacer(),
                      ...actions,
                    ],
                  ),
                  const SizedBox(height: 28),
                  Text(title,
                      style: const TextStyle(
                          fontSize: 26,
                          fontWeight: FontWeight.w900,
                          letterSpacing: -0.3)),
                  const SizedBox(height: 8),
                  Text(subtitle,
                      style: const TextStyle(
                          color: AppColors.inkSoft, fontSize: 15, height: 1.4)),
                  const SizedBox(height: 24),
                  child,
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class PasswordField extends StatefulWidget {
  const PasswordField({
    super.key,
    required this.controller,
    required this.label,
    this.validator,
    this.enabled = true,
    this.newPassword = false,
    this.textInputAction = TextInputAction.next,
    this.onSubmitted,
  });

  final TextEditingController controller;
  final String label;
  final FormFieldValidator<String>? validator;
  final bool enabled;
  final bool newPassword;
  final TextInputAction textInputAction;
  final ValueChanged<String>? onSubmitted;

  @override
  State<PasswordField> createState() => _PasswordFieldState();
}

class _PasswordFieldState extends State<PasswordField> {
  bool _hidden = true;

  @override
  Widget build(BuildContext context) {
    return TextFormField(
      controller: widget.controller,
      enabled: widget.enabled,
      obscureText: _hidden,
      autocorrect: false,
      enableSuggestions: false,
      autofillHints: [
        widget.newPassword ? AutofillHints.newPassword : AutofillHints.password
      ],
      textInputAction: widget.textInputAction,
      onFieldSubmitted: widget.onSubmitted,
      validator: widget.validator ??
          (v) => (v ?? '').isEmpty ? 'Enter your password.' : null,
      decoration: InputDecoration(
        labelText: widget.label,
        helperText: widget.newPassword
            ? 'At least 8 characters, with a letter and a number'
            : null,
        prefixIcon: const Icon(Icons.lock_outline_rounded),
        suffixIcon: IconButton(
          tooltip: _hidden ? 'Show password' : 'Hide password',
          onPressed: () => setState(() => _hidden = !_hidden),
          icon: Icon(_hidden
              ? Icons.visibility_outlined
              : Icons.visibility_off_outlined),
        ),
      ),
    );
  }
}

class EmailField extends StatelessWidget {
  const EmailField(
      {super.key,
      required this.controller,
      this.enabled = true,
      this.autofocus = false});

  final TextEditingController controller;
  final bool enabled;
  final bool autofocus;

  @override
  Widget build(BuildContext context) => TextFormField(
        controller: controller,
        enabled: enabled,
        autofocus: autofocus,
        keyboardType: TextInputType.emailAddress,
        autocorrect: false,
        autofillHints: const [AutofillHints.email],
        textInputAction: TextInputAction.next,
        validator: emailProblem,
        decoration: const InputDecoration(
          labelText: 'Email',
          prefixIcon: Icon(Icons.email_outlined),
        ),
      );
}

class CodeField extends StatelessWidget {
  const CodeField(
      {super.key,
      required this.controller,
      this.enabled = true,
      this.onSubmitted});

  final TextEditingController controller;
  final bool enabled;
  final ValueChanged<String>? onSubmitted;

  @override
  Widget build(BuildContext context) => TextFormField(
        controller: controller,
        enabled: enabled,
        keyboardType: TextInputType.number,
        autofillHints: const [AutofillHints.oneTimeCode],
        maxLength: 6,
        textAlign: TextAlign.center,
        style: const TextStyle(
            fontSize: 26, fontWeight: FontWeight.w800, letterSpacing: 10),
        onFieldSubmitted: onSubmitted,
        validator: (v) => RegExp(r'^\d{6}$').hasMatch((v ?? '').trim())
            ? null
            : 'Enter the 6-digit code from the email.',
        decoration: const InputDecoration(
          labelText: '6-digit code',
          counterText: '',
        ),
      );
}

/// A message under a form: red for errors, green for confirmations.
class FormMessage extends StatelessWidget {
  const FormMessage(this.message, {super.key, this.success = false});

  final String message;
  final bool success;

  @override
  Widget build(BuildContext context) {
    final color = success ? AppColors.sage : AppColors.danger;
    return Container(
      margin: const EdgeInsets.only(top: 14),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.1),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
              success
                  ? Icons.check_circle_outline
                  : Icons.error_outline_rounded,
              color: color,
              size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Text(message,
                style: TextStyle(
                    color: success ? AppColors.ink : AppColors.danger)),
          ),
        ],
      ),
    );
  }
}

class BusyButton extends StatelessWidget {
  const BusyButton(
      {super.key,
      required this.label,
      required this.busy,
      required this.onPressed});

  final String label;
  final bool busy;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => SizedBox(
        height: 54,
        child: FilledButton(
          onPressed: busy ? null : onPressed,
          child: busy
              ? const SizedBox.square(
                  dimension: 20,
                  child: CircularProgressIndicator(strokeWidth: 2))
              : Text(label,
                  style: const TextStyle(
                      fontSize: 16, fontWeight: FontWeight.w700)),
        ),
      );
}
