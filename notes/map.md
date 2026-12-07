# roombook — code map

Notes on how the repo is laid out and how a booking flows through it.
Line references are to the code as of commit `a4e14f5`.

## Folder tree

```
roombook-py/
├── .github/workflows/ci.yml   CI
├── checkpoints/               workshop checkpoint patches (s2-fix, s2-fast-track) + apply.sh
├── data/
│   ├── rooms.json             8 rooms (R101–R103, R201–R203, R301–R302), read-only
│   └── bookings.json          all bookings, rewritten on every change
├── docs/
│   ├── adr/0001-json-file-storage.md
│   ├── arena/                 core-rules.md, tunable-rules.md
│   ├── issues/                001-back-to-back.md, 002-friday-hours.md
│   ├── specs/0000-booking-rules.md
│   └── architecture-{light,dark}.png
├── src/roombook/
│   ├── models.py
│   ├── rules.py
│   ├── service.py
│   ├── store.py
│   └── cli.py
├── tests/                     conftest.py, test_rules.py, test_service.py
├── pyproject.toml             entry point: roombook = roombook.cli:main
└── README.md
```

## Module roles

| Module | Role |
| --- | --- |
| `models.py` | Data classes. `Room` is frozen. `Booking` has `day` and `minutes` properties and `to_dict` / `from_dict` for JSON. |
| `rules.py` | Pure functions with no I/O. `opening_hours(day)` gives a day's hours, `overlaps(...)` checks R3, and `validate_booking(...)` applies R1–R5 and returns a list of error codes. |
| `service.py` | `BookingService` holds the behaviour: `rooms`, `room`, `create_booking`, `cancel_booking`, `list_bookings`, `free_slots`. It raises `BookingError(codes)` and `UnknownRoom`. |
| `store.py` | Storage behind one small interface (`load_rooms`, `load_bookings`, `save_bookings`). `JsonStore` reads and writes `data/*.json`. `MemoryStore` is used by tests. |
| `cli.py` | argparse front end. It only parses input, calls the service and prints. Error codes become messages through `MESSAGES`. Exit code 0 means success and 2 means a booking or room error. |

Dependency direction: `cli → service → rules`, and `service → store → data/*.json`. `rules` and `models` depend on nothing else in the package.

## End-to-end flow: `roombook book`

```
cli.main ──► BookingService.create_booking ──► validate_booking (R1–R5)
                    │                                   │
                    │◄────────── [] / [codes] ──────────┘
                    ├─ errors → BookingError → stderr, exit 2
                    └─ ok → JsonStore.save_bookings → data/bookings.json
```

1. **Parse** (`src/roombook/cli.py:38-43`). The `book` subcommand takes `--room`, `--student`, `--start`, `--end` and `--group` (default 1). A global `--data` option sets the data folder (default `data`, relative to the current directory).
2. **Wire up** (`cli.py:52`). `BookingService(JsonStore(args.data))`.
3. **Convert and call** (`cli.py:64-71`). `--start` and `--end` go through `datetime.fromisoformat`, then `svc.create_booking(...)` is called.
4. **Find the room** (`service.py:30-34`, called at `service.py:45`). This loads `rooms.json` and looks for the id. If it isn't there, `UnknownRoom` is raised.
5. **Load existing bookings** (`service.py:46`, `store.py:36-40`). The whole of `bookings.json` is read, cancelled bookings included.
6. **Build the booking** (`service.py:47-54`). A new `Booking` gets `id = uuid4().hex[:8]`.
7. **Validate** (`service.py:55`, `rules.py:41-85`). `validate_booking` collects every failing code instead of stopping at the first one:
   - R1 `OUTSIDE_HOURS`: the day is open, start and end fall on the same date, and both are within the opening hours (`rules.py:51-59`).
   - R2 `BAD_LENGTH`: the length is between 30 and 180 minutes. R2 `NOT_ON_SLOT`: start and end are on :00 or :30 (`rules.py:61-65`).
   - Cancelled bookings, and the booking itself, are filtered out before R3 and R4 (`rules.py:67`).
   - R3 `OVERLAP`: no active booking in the same room overlaps. `overlaps` uses a strict `<`, so back-to-back bookings are allowed (`rules.py:32-34`, `69-74`).
   - R4 `DAILY_LIMIT`: the student has fewer than 2 active bookings that day across all rooms (`rules.py:76-79`).
   - R5 `OVER_CAPACITY`: the group size is not larger than `room.capacity` (`rules.py:81-83`).
8. **Reject or save** (`service.py:56-60`). If there are errors, `BookingError(errors)` is raised and nothing is written. Otherwise the booking is appended to the list and `store.save_bookings` is called.
9. **Write** (`store.py:42-46`). Each booking becomes a dict through `to_dict()`, with times saved as ISO to the minute. The whole of `data/bookings.json` is overwritten with indented JSON.
10. **Report** (`cli.py:72`, `75-78`). On success it prints `Booked: <id> | <room> | DD/MM HH:MM-HH:MM`. On `BookingError` it prints one `Error <CODE>: <message>` line per code to stderr and exits with 2.

## Mismatches between the docs and the code

1. **Friday hours (spec R1 vs `rules.py:25-29`).** The spec says Fri 08:00–14:00. `opening_hours` returns 08:00–22:00 for every day except Saturday, so a Friday booking from 13:30 to 14:30 is accepted. The spec's acceptance criterion expects `OUTSIDE_HOURS`. This is issue 002 and it is still open.
2. **Issue 001 vs the code.** Issue 001 describes back-to-back bookings being rejected. `overlaps` in the current code already uses a strict `<`, so this looks fixed (the change to `rules.py` was made in commit `e3079ea`), but `docs/issues/001-back-to-back.md` still describes it as open.
3. **README project map: `docs/specs/TEMPLATE.md`.** The README lists it, but the file doesn't exist. `docs/specs/` only contains `0000-booking-rules.md`.
4. **README: `CLAUDE.md.example`.** The README says a `CLAUDE.md.example` skeleton is in the repo. The file doesn't exist.
5. **README: issues 001–004.** The README map and the workshop table list four issues. Only `001` and `002` exist in `docs/issues/`.
6. **README: "Without installing: `python -m roombook.cli rooms` (from the `src` directory)".** `--data` defaults to `data`, relative to the current directory. Running from `src/` looks for `src/data/rooms.json`, which doesn't exist. To make it work you have to pass `--data ../data`.
7. **Room naming (spec vs data).** The spec's examples say "room 101" and "room 102". The real ids are `R101` and `R102`. The capacities do match: R102 holds 2.
8. **README project map leaves things out.** It doesn't mention `checkpoints/`, `docs/arena/`, `.github/workflows/` or `setup-report.txt`.

### Not a mismatch, but worth knowing
- There is no file locking. Every write reads the whole file, changes it and rewrites it, so two `book` commands running at once can lose one of the bookings. ADR 0001 accepts this risk on purpose for the CLI stage and plans a move to SQLite when an API is added.
- `create_booking` passes `group_size` both inside the `Booking` and as a separate argument to `validate_booking`. This is redundant but harmless, because both values are the same.
