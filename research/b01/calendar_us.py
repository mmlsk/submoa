"""NYSE schedule used by the study. No live calendar calls. Minutes since midnight ET."""
from datetime import date,datetime,time,timedelta
from .fence import DEV, NY, permit

HOLIDAYS = set("""
2016-02-15 2016-03-25 2016-05-30 2016-07-04 2016-09-05 2016-11-24 2016-12-26
2017-01-02 2017-01-16 2017-02-20 2017-04-14 2017-05-29 2017-07-04 2017-09-04 2017-11-23 2017-12-25
2018-01-01 2018-01-15 2018-02-19 2018-03-30 2018-05-28 2018-07-04 2018-09-03 2018-11-22 2018-12-05 2018-12-25
2019-01-01 2019-01-21 2019-02-18 2019-04-19 2019-05-27 2019-07-04 2019-09-02 2019-11-28 2019-12-25
2020-01-01 2020-01-20 2020-02-17 2020-04-10 2020-05-25 2020-07-03 2020-09-07 2020-11-26 2020-12-25
2021-01-01 2021-01-18 2021-02-15 2021-04-02 2021-05-31 2021-07-05 2021-09-06 2021-11-25 2021-12-24
2022-01-17 2022-02-21 2022-04-15 2022-05-30 2022-06-20 2022-07-04 2022-09-05 2022-11-24 2022-12-26
2023-01-02 2023-01-16 2023-02-20 2023-04-07 2023-05-29 2023-06-19 2023-07-04 2023-09-04 2023-11-23 2023-12-25
""".split())
EARLY=set("""
2016-11-25 2017-07-03 2017-11-24 2018-07-03 2018-11-23 2018-12-24
2019-07-03 2019-11-29 2019-12-24 2020-11-27 2020-12-24 2021-11-26
2022-11-25 2023-07-03 2023-11-24
""".split())

def calendar():
    d=date.fromisoformat(DEV[0])
    out={}
    while d.isoformat()<=DEV[1]:
        k=d.isoformat()
        if d.weekday()<5 and k not in HOLIDAYS:
            out[k]=780 if k in EARLY else 960
        d+=timedelta(days=1)
    return out

CAL=calendar()
DAYS=list(CAL)
TEST=[d for d in DAYS if d>='2018-01-01']
IDX={d:i for i,d in enumerate(DAYS)}

def stamp(d,m):
    permit(d,d,'calendar')
    return datetime.combine(date.fromisoformat(d),time(*divmod(m,60)),tzinfo=NY)

def span(y):
    ds=[d for d in CAL if d.startswith(str(y))]
    return permit(ds[0],ds[-1],'bars')
