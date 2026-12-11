"""Synthetic patient isolation and study membership tests (no clinical data)."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recepcion" / "app"))
from clinical_study_index import init_schema, create_study, attach_video, list_studies, attach_document, document_memberships

class ClinicalStudiesTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("""CREATE TABLE videos(id TEXT PRIMARY KEY,
            clinical_patient_id TEXT, recorded_at TEXT, size_bytes INTEGER,
            archived_at TEXT)""")
        self.db.executemany("INSERT INTO videos VALUES(?,?,?,?,?)", [
            ("v1","p1","2026-12-10T15:00:00+00:00",100,None),
            ("v2","p2","2026-12-10T15:00:00+00:00",200,None),
            ("v3","p1","2026-12-10T15:00:00+00:00",300,"archived")])
        init_schema(self.db)
        init_schema(self.db)
        self.s1=create_study(self.db,"p1","cistoscopia","2026-12-10T10:00:00-05:00")
        self.s2=create_study(self.db,"p2","ecografia","2026-12-10T10:00:00-05:00")
    def tearDown(self):
        self.db.close()
    def test_patient_isolation(self):
        for p,s,v in [("p1",self.s1,"v2"),("p2",self.s1,"v1"),
                      ("p1",self.s2,"v1"),("p1",self.s1,"v3")]:
            with self.assertRaises(ValueError):
                attach_video(self.db,p,s,v)
        self.assertTrue(attach_video(self.db,"p1",self.s1,"v1"))
        self.assertFalse(attach_video(self.db,"p1",self.s1,"v1"))
        self.assertEqual(list_studies(self.db,"p1")[0]["videos"][0]["id"],"v1")
        self.assertEqual(list_studies(self.db,"p2")[0]["videos"],[])
    def test_cannot_attach_same_video_to_two_studies(self):
        attach_video(self.db,"p1",self.s1,"v1")
        s3=create_study(self.db,"p1","cistoscopia","2026-12-11T10:00:00-05:00")
        with self.assertRaises(ValueError):
            attach_video(self.db,"p1",s3,"v1")
        self.assertEqual([x["id"] for x in list_studies(self.db,"p1")],[s3,self.s1])
    def test_document_membership(self):
        allowed={("receta","r1"),("informe","i1")}
        self.assertTrue(attach_document(self.db,"p1",self.s1,"receta","r1",allowed))
        self.assertFalse(attach_document(self.db,"p1",self.s1,"receta","r1",allowed))
        self.assertEqual(document_memberships(self.db,"p1")[("receta","r1")]["id"],self.s1)
        self.assertEqual(document_memberships(self.db,"p2"),{})
        for p,s,k,d in [("p2",self.s1,"receta","r1"),("p1",self.s2,"receta","r1"),("p1",self.s1,"receta","foreign")]:
            with self.assertRaises(ValueError):
                attach_document(self.db,p,s,k,d,allowed)
    def test_invalid_input(self):
        for typ,date in [("invalid","2026-12-10T10:00:00-05:00"),
                         ("cistoscopia","2026-12-10T10:00:00")]:
            with self.assertRaises(ValueError):
                create_study(self.db,"p1",typ,date)

if __name__=="__main__":
    unittest.main()
