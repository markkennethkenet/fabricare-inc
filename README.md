# FabriCare

**A smart fabric care mobile application with CNN-based fabric identification, damage detection and AI-assisted care recommendations.**

FabriCare helps people look after their clothes. Take one to three photos of a garment and the app identifies its fabric, marks visible damage, rates its condition, estimates how long it will last, and recommends how to wash, dry, iron and store it. It runs on Android and in a web browser from one Flutter code base, with a Python API behind it.

**Live system:** https://fabricare1.vercel.app

Capstone project, Bachelor of Science in Information Technology, Institute of Computing, Davao del Norte State College.

## Contents

- [User roles](#user-roles)
- [Features](#features)
- [Technologies](#technologies)
- [System requirements](#system-requirements)
- [Installation](#installation)
- [Database setup](#database-setup)
- [Environment variables](#environment-variables)
- [Run the system locally](#run-the-system-locally)
- [Build the Android app](#build-the-android-app)
- [Tests](#tests)
- [Deployment](#deployment)
- [Project structure](#project-structure)
- [Limitations](#limitations)
- [Development team](#development-team)

## User roles

| Role | What they can do |
|---|---|
| **User** | Scan garments, review damage findings, keep a scan history, read care tips, receive notifications, manage their own profile and password |
| **Administrator** | Everything a user can do, plus create accounts, resend temporary passwords, and view the activity log. Also alerted to new sign-ups and repeated failed sign-ins |

## Features

### Garment scanning

| Feature | Description | Code |
|---|---|---|
| Smart camera and gallery upload | Guides the user on light, motion, focus and framing. Accepts front, back and close-up photos | [smart_capture_screen.dart](lib/screens/scan/smart_capture_screen.dart), [scan_screen.dart](lib/screens/scan/scan_screen.dart) |
| Photo quality check | Rejects dark, overexposed or blurry photos, and photos with no fabric in them | [image_processing.py](image_processing.py), [fabric_presence.py](fabric_presence.py) |
| Fabric identification | Identifies cotton, denim, linen, polyester, silk and wool with a score. If the score is too low, it asks for a better photo instead of guessing | [fabricare_api.py](fabricare_api.py), [model_runtime.py](model_runtime.py) |
| Choice of three models | ConvNeXt-Tiny CNN (recommended), GLCM + SVM, or GLCM + Decision Tree | [fabric_model_picker.dart](lib/screens/scan/fabric_model_picker.dart) |
| Damage detection | Marks holes, stains, pilling and needle marks on the photo | [fabricare_api.py](fabricare_api.py), [garment_mask.py](garment_mask.py) |
| Damage review | The user confirms or dismisses each finding, and the results are recalculated | [scan_result_screen.dart](lib/screens/scan/scan_result_screen.dart) |
| Garment details | Optional garment history, wear and wash habits, and care label limits, used in the assessment | [ocr_label_screen.dart](lib/screens/scan/ocr_label_screen.dart), [assessment.py](assessment.py) |

### Results and care advice

| Feature | Description | Code |
|---|---|---|
| Fabric health score | A score out of 100 and a condition rating, based on the type and extent of damage | [assessment.py](assessment.py) |
| Lifespan estimate | Estimated remaining months of use, from the fabric, its condition and how it is worn and washed | [assessment.py](assessment.py) |
| Care recommendation | A trained model picks the laundry mode. Drying, ironing and stain advice follows, within the limits of the care label | [care_model.py](care_model.py) |
| Risk alerts | Warns about care that could make the damage worse | [assessment.py](assessment.py) |
| Plain-language advice (optional) | Google Gemini rewords the advice. If it is unavailable, the original advice is shown | [gemini_care.py](gemini_care.py) |
| Scan history and comparison | Saves scans on the device to reopen, filter, compare, annotate or delete | [history_screen.dart](lib/screens/history/history_screen.dart), [history_store.dart](lib/services/history_store.dart) |
| Care tips | Searchable care guide for each fabric | [tips_screen.dart](lib/screens/tips/tips_screen.dart) |

### Accounts and email

| Feature | Description | Code |
|---|---|---|
| Registration with email verification | Emails a 6-digit code that expires in 15 minutes, works once and locks after five wrong tries. The account cannot be used until it is verified | [auth_routes.py](auth_routes.py), [email_codes.py](email_codes.py) |
| Email or Google sign-in | Email and password, or a Google account with a verified email | [auth_routes.py](auth_routes.py), [login_screen.dart](lib/screens/auth/login_screen.dart) |
| Forgot and reset password | Emails a one-time reset code. A reset signs the account out everywhere | [auth_routes.py](auth_routes.py), [forgot_password_screen.dart](lib/screens/auth/forgot_password_screen.dart) |
| Accounts created by an administrator | Generates a temporary password and emails it. It expires after 72 hours | [admin_routes.py](admin_routes.py), [manage_users_screen.dart](lib/screens/admin/manage_users_screen.dart) |
| Forced password change | A user with a temporary password must replace it before using anything else | [auth_routes.py](auth_routes.py), [change_password_screen.dart](lib/screens/auth/change_password_screen.dart) |
| Branded emails | Responsive emails with the FabriCare logo and colors | [mailer.py](mailer.py) |
| Profile | Update name, phone and location, and change password | [profile_screen.dart](lib/screens/profile/profile_screen.dart) |

### Notifications and activity log

| Feature | Description | Code |
|---|---|---|
| Real-time notifications | New notifications and the unread count appear without refreshing, over Server-Sent Events. Each can be marked read or unread | [notifications.py](notifications.py), [notification_service.dart](lib/services/notification_service.dart) |
| Scheduled reminders | A daily job reminds users who have not signed in for a week | [notifications.py](notifications.py), [vercel.json](vercel.json) |
| Activity log | Records the user, role, action, module, description, status, and date and time of account, security, administrator and scanning activities | [activity_log.py](activity_log.py), [scan_activity.py](scan_activity.py) |
| Log viewer | Administrators only, with search and filters for module, action, status and date | [activity_log_screen.dart](lib/screens/admin/activity_log_screen.dart) |
| Protected logs | The API has no way to edit or delete entries, and database triggers block both where the host allows triggers | [database.py](database.py) |
| Log-driven notifications | Logged events such as sign-ins, failed sign-ins and password changes notify the people concerned | [notifications.py](notifications.py) |

### Model results

Results on held-out test data that was not used for training. The app uses the models in bold.

| Task | Model | Result |
|---|---|---|
| Fabric identification (562 photos) | **ConvNeXt-Tiny** | 86.83% accuracy, 0.844 macro F1 |
| | GLCM + SVM | 63.70% accuracy, 0.625 macro F1 |
| | GLCM + Decision Tree | 48.40% accuracy, 0.473 macro F1 |
| Care recommendation (828 records) | **Decision Tree** | 92.51% agreement with the reference care rules |
| | Random Forest | 92.39% |
| | SVM | 91.43% |
| Damage detection (452 photos) | **YOLOv8** | 0.409 mAP50 |

See [the models, formulas and objectives](docs/REPORT_models_formulas_objectives.md) and [the scientific basis](docs/FABRICARE_SCIENTIFIC_BASIS.md).

## Technologies

| Part | Technologies |
|---|---|
| Mobile and web app | Flutter 3.41.4, Dart, Hive (scan history on the device) |
| API | Python 3.12, Flask, Waitress |
| Machine learning | TensorFlow/Keras, PyTorch, Ultralytics YOLOv8, scikit-learn, scikit-image, OpenCV |
| Database | MySQL or MariaDB (PostgreSQL is also supported) |
| Integrations | Google Sign-In, SMTP email, Google Gemini API (optional) |
| Hosting | Vercel (web app, API container and scheduled job), Aiven for MySQL |

## System requirements

**To use the app**

- Android 7.0 or later, or a current web browser
- A camera, or garment photos already on the device
- An internet connection, because photos are analyzed on the server

**To run it locally**

- Windows 10 or 11 with PowerShell, which the setup scripts use
- Python 3.12 (the saved models need this version)
- Flutter 3.41.4
- MySQL 8 or MariaDB, for example from XAMPP
- Android Studio with the Android SDK, and JDK 17, to build the Android app
- Several gigabytes of free disk space for the machine learning packages

## Installation

```powershell
git clone https://github.com/markkennethkenet/fabricare-inc.git
cd fabricare-inc
```

Install the API packages into `.venv-api`:

```powershell
.\scripts\setup_api.ps1
```

If Python 3.12 is not in the default location, add `-Python312 'C:\path\to\python.exe'`.

Install the app packages:

```powershell
flutter pub get
```

Create your settings file:

```powershell
Copy-Item .env.example .env
```

The trained models are already in [`model/`](model), so there is nothing else to download.

## Database setup

1. Start MySQL or MariaDB.
2. In `.env`, set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD` and `MYSQL_DATABASE` to match your server. The template uses port 3307; a default MySQL or XAMPP installation uses 3306.
3. Start the API. It creates the database and any missing tables by itself.

To create the tables by hand instead, run [`mysql/schema.sql`](mysql/schema.sql).

| Table | Contents |
|---|---|
| `users` | Accounts, roles, and verification and temporary password status |
| `auth_tokens` | Signed-in sessions |
| `email_codes` | Hashed verification and reset codes |
| `activity_logs` | Audit trail |
| `notifications` | Notifications for each user |

**Create the first administrator.** Register and verify an account in the app, then run:

```powershell
.\.venv-api\Scripts\python.exe .\scripts\set_user_role.py your-email@example.com admin
```

## Environment variables

Set these in `.env` for local use, or in the hosting provider's settings. [`.env.example`](.env.example) is the template. **Never commit `.env`**; Git already ignores it.

| Variable | Needed for | Description |
|---|---|---|
| `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` | Accounts | Database connection |
| `MYSQL_SSL_CA` or `MYSQL_SSL_CA_PEM` | Hosted database | CA certificate, as a file path or as text |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Email | Any SMTP provider. Gmail needs an App Password |
| `FABRICARE_EMAIL_CONSOLE` | Local testing | `1` prints emails in the API window instead of sending them. Do not use it on a hosted server |
| `FABRICARE_SECRET_KEY` | Hosted notifications | Long random value that signs live notification tickets |
| `CRON_SECRET` | Hosted reminders | Long random value that protects the scheduled job |
| `FABRICARE_SCHEDULER` | Reminders on other hosts | `1` sends reminders from `serve_api.py` instead of Vercel Cron |
| `GOOGLE_CLIENT_IDS` | Optional | Replaces the built-in Google client IDs. Leave it empty to turn Google sign-in off |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_SEND_PHOTO` | Optional | Plain-language care advice. Set `GEMINI_SEND_PHOTO=false` to keep photos from being sent to Google |

Registration, password reset and administrator-created accounts need either the SMTP settings or `FABRICARE_EMAIL_CONSOLE=1`.

## Run the system locally

**1. Start the API** and keep the window open:

```powershell
.\.venv-api\Scripts\python.exe .\fabricare_api.py
```

Open http://127.0.0.1:5000/health/ready. `"ready": true` means the API can reach the database.

**2. Start the app** in a second window.

In Chrome:

```powershell
flutter run -d chrome --dart-define=API_BASE_URL=http://127.0.0.1:5000
```

In the Android emulator:

```powershell
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:5000
```

On an Android phone connected by USB with USB debugging on, start the API with this command instead, which also connects the phone to it:

```powershell
.\scripts\start_dev.ps1
```

```powershell
flutter run --dart-define=API_BASE_URL=http://127.0.0.1:5000
```

Without `API_BASE_URL`, the app uses the hosted API. See [the API guide](docs/api-runtime.md) for Wi-Fi testing and model settings.

## Build the Android app

```powershell
.\scripts\build_android_release.ps1
```

The APK is saved to `build\app\outputs\flutter-apk\app-release.apk` and uses the hosted API. To install it, copy it to the phone, open it, and allow installation from that source when Android asks.

## Tests

API tests:

```powershell
.\.venv-api\Scripts\python.exe -m unittest discover -p "test_*.py"
```

App tests:

```powershell
flutter test
```

## Deployment

Vercel builds the web app and the API container whenever `main` is updated. [`vercel.json`](vercel.json) routes `/api` to the API and schedules the daily reminder job. Set the environment variables in the Vercel project, then redeploy for changes to take effect.

Check https://fabricare1.vercel.app/api/health/ready after each deployment. See [the Vercel guide](docs/vercel-deployment.md) for details.

## Project structure

```text
lib/                 Flutter app
  screens/             Screens, grouped by module (admin, auth, scan, history, ...)
  services/            API client, sign-in, notifications, history storage
  models/, widgets/    Data classes and shared interface parts
fabricare_api.py     API entry point and scan routes
auth_routes.py       Registration, sign-in, verification, password reset
admin_routes.py      User management and log viewer
notifications.py     Live notifications and reminders
activity_log.py      Audit trail (scan entries: scan_activity.py)
mailer.py            Branded emails
assessment.py        Health score, lifespan and care rules
model/               Trained models and their test reports
mysql/schema.sql     Database schema
scripts/             Setup, build, training and maintenance scripts
docs/                Technical documentation
test/, test_*.py     App tests and API tests
web/, android/       Platform files
```

## Limitations

- FabriCare recognizes six fabrics and judges only what a photo can show. It does not replace laboratory testing, and the garment's own care label always comes first.
- Scans are stored on the device, so they do not move to another phone.
- Scans need an internet connection unless the API runs locally.

## Development team

- Carl Khian W. Aguirre
- Roxane G. Cabanig
- Mark Kenneth S. Torres

Institute of Computing, Davao del Norte State College, Panabo City, Davao del Norte, Philippines
