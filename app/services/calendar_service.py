import os
from datetime import date, datetime
from icalendar import Calendar
from icalendar.cal import event
from app.schemas import UpcomingEvent

class CalendarService:
    def __init__(self, ics_file_path: str = "my_calendar.ics"):
        self.ics_file_path = ics_file_path

    def _read_ics(self) -> bytes:
        if not os.path.exists(self.ics_file_path):
            return b""
        with open(self.ics_file_path, "rb") as f:
            return f.read()

    def extract_month_events(self, reference_date: date) -> list[UpcomingEvent]:
        raw_data = self._read_ics()
        if not raw_data:
            return []

        cal = Calendar.from_ical(raw_data)
        extracted: list[UpcomingEvent] = []

        """
        TODO (CHALLENGE 1 - CALENDAR LOGIC):
        1. Loop over components using: `for component in cal.walk('VEVENT'):`
        2. Extract title: `summary = str(component.get('summary', ''))`
        3. Extract the date: `dtstart = component.get('dtstart')`
           Notice: `dtstart.dt` can be either a `datetime` or a `date` object.
           Normalize it to a pure `date` object (if isinstance(event_dt, datetime): event_dt = event_dt.date()).
        4. FILTER RULES:
           - The event must happen ON or AFTER `reference_date` (event_dt >= reference_date).
           - The event must happen within the same month and year as `reference_date`
             (event_dt.month == reference_date.month and event_dt.year == reference_date.year).
        5. If valid, append `UpcomingEvent(title=summary, date=event_dt, estimated_cost=0.0)` to `extracted`.
        """

        # --- Your loop and extraction here ---
        for component in cal.walk('VEVENT'):
                    summary = str(component.get('summary', ''))

                    # icalendar wraps the date, we must call .dt to get the python object
                    dtstart_prop = component.get('dtstart')
                    if not dtstart_prop:
                        continue

                    event_dt = dtstart_prop.dt

                    if isinstance(event_dt, datetime):
                        event_dt = event_dt.date()

                    # Filter: must be same month/year AND on or after the reference_date
                    if (event_dt.month == reference_date.month and
                        event_dt.year == reference_date.year and
                        event_dt >= reference_date):

                        extracted.append(UpcomingEvent(
                            title=summary,
                            date=event_dt,
                            estimated_cost=0.0
                        ))
        return extracted
