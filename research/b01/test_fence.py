import datetime as dt
import unittest
import tempfile
from pathlib import Path
from .fence import (permit, position, file_in, Denied, A, PURPOSES, issue, consume, choose)


class Perimeter(unittest.TestCase):
    def test_ranges(self):
        for kind in PURPOSES:
            for a,b in [('2016-01-31','2016-02-01'), ('2023-12-29','2024-01-01'),
                        ('2024-01-19','2024-01-20'), A, ('2025-05-30','2025-06-02'),
                        ('2025-06-02','2026-09-30'),('2026-10-01','2026-10-01'),
                        (None,None),('2021-02-29','2021-03-10'),('2019-08-01','2017-01-01')]:
                with self.assertRaises(Denied):
                    permit(a,b,kind)
        with self.assertRaises(Denied):
            permit('2020-03-01','2020-04-01','full')
        with self.assertRaises(Denied):
            permit(dt.datetime(2020,1,3),'2020-02-01','bars')
        self.assertEqual(permit('2023-12-28',dt.datetime(2023,12,30,2,tzinfo=dt.UTC),
                                'bars')[1], '2023-12-29')

    def test_crossing(self):
        for a,b,c in [('2023-12-29','2024-02-05','2024-02-06'),
                      ('2019-12-31','2020-01-02','2020-01-03'),
                      ('2020-01-06','2020-01-10','2020-01-09')]:
            with self.assertRaises(Denied):
                position(a,b,c)

    def test_paths(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve()
            (p/'one').touch()
            (p/'other').symlink_to(p/'one')
            t=('2021-01-15','2021-01-15','quote')
            paths={'one':t,'other':t}
            self.assertEqual(file_in(p,'one',paths,*t), p/'one')
            for name in ['*','../one','pooled','other','/etc/hosts']:
                with self.assertRaises(Denied):
                    file_in(p,name,paths,*t)

    def test_ticket(self):
        h=dict.fromkeys(('data','code','definition','protocol'),'f'*64)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Denied):
                issue(d,[],h)
            r=dict(id='SIM',gates={'all':True},status='DEV_ONLY',intact=True,lower=2,turnover=5)
            rows=[r,dict(r,id='A',lower=1),dict(r,id='B',turnover=6),dict(r,id='Z'),
                  dict(r,id='FAKE',lower=20,intact=False)]
            self.assertEqual(choose(rows)['id'],'SIM')
            t=issue(d,rows,h)
            with self.assertRaises(FileExistsError):
                issue(d,rows,h)
            with self.assertRaises(Denied):
                consume(d,t,{},lambda *_:None)
            def fault(*a):
                self.assertTrue((Path(d)/'A.spent').is_file())
                raise RuntimeError('synthetic failure')
            with self.assertRaises(RuntimeError):
                consume(d,t,h,fault)
            with self.assertRaises(FileExistsError):
                consume(d,t,h,fault)
