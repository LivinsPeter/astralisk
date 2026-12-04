# GazeOpen Progress

| Phase | Status | Date | Notes |
|---|---|---|---|
| 1 | done | 2026-12-04 | Scaffold, Python 3.12 x64 environment, editable install, and model download completed. Pure tests: 8 passed. Camera verification passed twice after adjusting FPS measurement to exclude startup: headless 29.7 FPS and visual 29.6 FPS; face ratio and iris ratio were 1.0 in both runs, median inference 16.0 ms, brightness 137.5 and 135.4. User confirmed iris points stayed correctly aligned during movement and head turns. |

## Human checks

- [x] Headless camera verification: 300 frames, 29.7 FPS, face ratio 1.0, iris ratio 1.0, median inference 16.0 ms, brightness 137.5, passed=true.
- [x] Visual camera verification: 300 frames, 29.6 FPS, face ratio 1.0, iris ratio 1.0, median inference 16.0 ms, brightness 135.4, passed=true; user confirmed points stayed on the irises while looking around and turning the head slightly.
