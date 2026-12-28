"""Run once: downloads pinned browser libraries so the app serves them itself."""
import pathlib, urllib.request
out = pathlib.Path(__file__).parent / "static/vendor"; out.mkdir(exist_ok=True)
for p in ("react@18.3.1/umd/react.production.min.js", "react-dom@18.3.1/umd/react-dom.production.min.js", "htm@3.1.1/dist/htm.umd.js"):
    urllib.request.urlretrieve("https://cdn.jsdelivr.net/npm/" + p, out / p.split("/")[-1]); print("saved", p)
