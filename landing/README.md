# FabriCare AI landing page

A static page (`index.html`, `styles.css`, `script.js`, `assets/`) with no build step. It covers Section IV of the capstone checklist: overview, features, screenshots for members and administrators, demo video, system requirements, download and installation, user manual and troubleshooting, the team, and a footer.

Preview it locally:

```powershell
python -m http.server 8090 --directory landing
```

## Before you publish

| What | Where it goes | Notes |
|---|---|---|
| Android APK | A GitHub release on `markkennethkenet/fabricare-inc`, asset named exactly `FabriCare.apk` | Every Download button links to `releases/latest/download/FabriCare.apk`, so the newest release is always served. Use a **release** build (`flutter build apk --release` with `API_BASE_URL` set to the hosted API). |
| User manual | `landing/docs/FabriCare-User-Manual.pdf` | Rename the link in `index.html` (two places) if the LMS needs `GroupXX_FabriCare_UserManual.pdf`. |
| Demo video | `landing/media/fabricare-demo.mp4` | Use a web-sized MP4 (about 10 MB, H.264). If the file is missing, the player shows a still and a short note. The chapter buttons in `index.html` use `data-seek` in seconds; update them if the video changes. |
| Team roles | `<span class="team__role" data-role></span>` in the Team section | Empty roles are hidden. Fill in Programmer, System Analyst or Documentarian for each member. |
| Version | Hero and Install sections ("1.0.5") | Update with each release. |

## Hosting

The page is served with the web app at <https://fabricare1.vercel.app/landing/>. `scripts/build_web_vercel.sh` copies this folder into the web build, so every push to `main` publishes it. All links inside the page are relative, so the folder also works on any other static host.

## Where the content comes from

- Objectives, scope, intended users and model scores: the final manuscript (Chapters 1 to 4).
- Care label wording: the app's own default drying and ironing advice in `care_model.py`. The symbols follow ISO 3758.
- Screenshots: the real app (Flutter web build) after a real scan of a worn cotton garment, run against a local copy of the API with sample accounts (`example.com` addresses). No real user data appears.
