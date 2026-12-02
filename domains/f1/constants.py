DRY = ("SOFT", "MEDIUM", "HARD")
WET = ("INTERMEDIATE", "WET")
COMPOUNDS = DRY + WET

COMPOUND_COLORS = {"SOFT": "#e8002d", "MEDIUM": "#ffd12e", "HARD": "#f0f0ec", "INTERMEDIATE": "#43b02a", "WET": "#0067ad"}

# FastF1 track status codes
TRACK_STATUS = {"1": "GREEN", "2": "YELLOW", "4": "SC", "5": "RED", "6": "VSC", "7": "VSC_ENDING"}


def status_label(codes: str) -> str:
    """Most severe status seen during a lap."""
    for code, label in (("5", "RED"), ("4", "SC"), ("6", "VSC"), ("7", "VSC_ENDING"), ("2", "YELLOW")):
        if code in (codes or ""):
            return label
    return "GREEN"


def is_neutralised(codes: str) -> bool:
    return any(c in (codes or "") for c in "4567")


# Green-flag pit lane time loss priors (seconds), by keyword in the event name.
PIT_LOSS_PRIORS = {
    "Bahrain": 23.0, "Saudi": 20.5, "Australian": 19.5, "Japanese": 22.5, "Chinese": 23.0,
    "Miami": 20.5, "Emilia": 26.0, "Monaco": 20.0, "Canadian": 18.5, "Spanish": 22.0,
    "Austrian": 20.5, "British": 20.5, "Hungarian": 21.5, "Belgian": 21.0, "Dutch": 21.5,
    "Italian": 24.0, "Azerbaijan": 21.0, "Singapore": 28.0, "United States": 21.0,
    "Mexico": 22.0, "São Paulo": 21.5, "Brazil": 21.5, "Las Vegas": 21.0, "Qatar": 25.0,
    "Abu Dhabi": 22.0, "Sakhir": 23.0, "Styrian": 20.5, "Tuscan": 26.0, "Portuguese": 22.0,
    "Eifel": 22.0, "Turkish": 22.0, "French": 25.0, "Russian": 26.0, "German": 21.0,
}
DEFAULT_PIT_LOSS = 22.0

# Probability of a safety car starting on any given racing lap.
SC_PER_LAP = {"Monaco": 0.025, "Singapore": 0.035, "Azerbaijan": 0.035, "Saudi": 0.035, "Las Vegas": 0.03,
              "Miami": 0.025, "Australian": 0.03, "Canadian": 0.03, "Italian": 0.02}
DEFAULT_SC_PER_LAP = 0.018


def lookup(table: dict, event_name: str, default):
    for key, value in table.items():
        if key.lower() in (event_name or "").lower():
            return value
    return default
