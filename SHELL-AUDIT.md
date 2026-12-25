# Shell audit before migration

Baseline: 55bf20b5c4a8f6a0752bb98f7c5ddc2fd7c66ab5. GitHub HTML searches for doctype and each stylesheet found 22 pages. This records source markers, not rendered appearance.

Cinematic means cinematic.css (8). Old shell means non-cinematic (14): 13 styles.css migration targets and one exception. demos/index.html uses neither stylesheet: inline fallback, noindex and immediate refresh to https://elusionworks.com/demos/. Keep the redirect unchanged.

| Page | Baseline shell |
| --- | --- |
| 404.html | Old shell |
| a-list.html | Old shell |
| a-list/3d-generation.html | Old shell |
| a-list/image-editing.html | Old shell |
| a-list/image-generation.html | Old shell |
| a-list/music-generation.html | Old shell |
| a-list/upscaling.html | Old shell |
| a-list/video-generation.html | Old shell |
| a-list/voice-tts.html | Old shell |
| about.html | Cinematic |
| blog-welcome.html | Old shell |
| blog.html | Cinematic |
| contact.html | Cinematic |
| demos/index.html | Old shell (redirect exception) |
| gallery.html | Cinematic |
| index.html | Cinematic |
| music.html | Old shell |
| news.html | Cinematic |
| privacy.html | Cinematic |
| store.html | Cinematic |
| tools.html | Old shell |
| videos.html | Old shell |

Run `python3 scripts/check_shells.py` to check the 13 targets against the cinematic shell markers.
