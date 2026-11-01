from datetime import date, datetime
from pathlib import Path
from typing import Union
from icalendar import Calendar
from app.schemas import UpcomingEvent

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_ICS_PATH = BASE_DIR / "my_calendar.ics"


class CalendarService:
    def __init__(self, ics_file_path: Union[str, Path] = DEFAULT_ICS_PATH):
        self.ics_file_path = Path(ics_file_path)

    def _read_ics(self) -> bytes:
        if not self.ics_file_path.exists():
            return b""
        return self.ics_file_path.read_bytes()

    def extract_month_events(self, reference_date: date) -> list[UpcomingEvent]:
        raw_data = self._read_ics()
        if not raw_data:
            return []

        cal = Calendar.from_ical(raw_data)
        extracted: list[UpcomingEvent] = []

        for component in cal.walk("VEVENT"):
            summary = str(component.get("summary", "")).strip()
            if not summary:
                continue

            dtstart_prop = component.get("dtstart")
            if not dtstart_prop:
                continue

            event_dt = dtstart_prop.dt
            if isinstance(event_dt, datetime):
                event_dt = event_dt.date()

            dtend_prop = component.get("dtend")
            event_end_dt = event_dt
            if dtend_prop:
                event_end_dt = dtend_prop.dt
                if isinstance(event_end_dt, datetime):
                    event_end_dt = event_end_dt.date()

            # Inclure les événements qui commencent à partir de reference_date (ou toujours en cours) dans ce mois
            is_in_target_month = (
                event_dt.year == reference_date.year and event_dt.month == reference_date.month
            )
            is_upcoming_or_ongoing = event_dt >= reference_date or event_end_dt > reference_date

            if is_in_target_month and is_upcoming_or_ongoing:
                extracted.append(
                    UpcomingEvent(
                        title=summary,
                        date=event_dt,
                        estimated_cost=0.0,
                    )
                )

        extracted.sort(key=lambda e: e.date)
        return extracted
