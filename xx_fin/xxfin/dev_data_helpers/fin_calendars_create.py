from xxfin.fin_calendar import KNOWN_CALENDAR, FinCalendar


def run():
    for name in KNOWN_CALENDAR.s_dir:
        FinCalendar(name = name, _replace = True).save().throw()

if __name__ == '__main__':
    run()
