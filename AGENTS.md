# AGENTS.md

## Layout

- `observer/app.py`: the server. The web port (page, sign-in, viewer stream) and the camera port (frames from the Pi), the model thread, and how a frame reaches the viewers.
- `observer/vision.py`: SCRFD 2.5G and ArcFace w600k_r50 on the Intel GPU through OpenVINO, and the enrolled people.
- `observer/gate.py`: sign-in through auth.zyx.tw, the Python form of zyx-tw/auth `client/gate.ts`. Keep the two alike.
- `observer/store.py`: sessions and spent token ids in SQLite.
- `web/`: the page. It draws a frame the moment it arrives and the newest faces on top.
- `pi/`: the sender on the Pi and its systemd unit.
- `scripts/`: enrolment from gallery.winlab.tw and a check of saved frames.
- `/review/<file>`: owner-only files in `<data>/review` (a page and face thumbnails of proposed members), for the owner to confirm before enrolment.
- `bench/`: the timing script behind the model choice in the README.
- `deploy/`: the release bundle, its smoke test, the start script land runs, the unit hardening, the env file shape and the venv install script. A merge to `main` deploys through land; wait with `golem-watch zyx-tw/observer <sha>`.

## Rules

- Nothing from the camera is written to disk: no frames, no clips, no faces of unknown people. Frames live in memory until the next one replaces them.
- Only enrolled people get a name; everyone else is "unknown" and leaves no trace.
- Enrol only current lab members on portal's list, never alumni or guests, with at least 5 faces that agree. Anyone asking to be removed is removed at once with `scripts/forget.py`.
- people.json holds vectors and the list of files they came from (gallery photos or Photos asset ids), never photos.
- `<data>/review` holds thumbnails of proposed lab members only, never of anyone else, and is emptied once the owner has decided.
- The page and the stream both check the session and ask auth.zyx.tw whether it still stands. The stream checks Origin.
- Log with `otel.log()`: counts, timings and error types. Never images, vectors, names or tokens.
- Video never waits for the model: send each frame to the viewers first, then run the model on the newest frame.
- Changing the recogniser changes every vector: enrol everyone again.

## Verify

```sh
python3 -m unittest discover -s tests -t .
python3 scripts/check.py /var/lib/observer/people.json /var/lib/observer/models frame.jpg
```

Then open https://observer.zyx.tw/?stats signed in, and read the latency lines.
