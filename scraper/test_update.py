"""Offline tests for update.py. Run: python3 -m unittest discover scraper"""
import datetime as dt
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import update as U

FX = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 11)

FEEDS = {
    "inspirehep.net/api/conferences": "inspire_conf.json",
    "inspirehep.net/api/jobs": "inspire_jobs.json",
    "hyperspace.uni-frankfurt.de/category/conferences/feed": "hyperspace_conf.xml",
    "hyperspace.uni-frankfurt.de/tag/phd/feed": "hyperspace_phd.xml",
    "lisamission.org/category/news/conferences/feed": "lisa_conf.xml",
    "jobs.ac.uk/feeds/subject-areas/physics-and-astronomy": "jobsac.xml",
    "indico.ictp.it/category/2l131/events.ics": "ictp.ics",
    "hyperspace.uni-frankfurt.de/2026/11/20/": "hyperspace_post.html",
}


def fake_get(url):
    if url.endswith("/robots.txt"):
        return b"User-agent: *\nDisallow: /admin/\n"
    for k, f in FEEDS.items():
        if k in url:
            return (FX / f).read_bytes()
    if url.endswith("/events.ics"):
        return b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
    raise OSError("no fixture for " + url)


class Dates(unittest.TestCase):
    def test_single(self):
        self.assertEqual(U.find_dates("until the deadline on January 15 2027")[0][1], dt.date(2027, 1, 15))
        self.assertEqual(U.find_dates("by 4th January, 2027")[0][1], dt.date(2027, 1, 4))
        self.assertEqual(U.find_dates("on 1 Sept 2027")[0][1], dt.date(2027, 9, 1))
        self.assertEqual(U.find_dates("2027-02-28")[0][1], dt.date(2027, 2, 28))

    def test_ranges(self):
        self.assertEqual(U.find_range("June 21-26th 2027 in Görlitz"), (dt.date(2027, 6, 21), dt.date(2027, 6, 26)))
        self.assertEqual(U.find_range("from 10 May to 18 June 2027"), (dt.date(2027, 5, 10), dt.date(2027, 6, 18)))
        self.assertEqual(U.find_range("May 10 – June 18, 2027"), (dt.date(2027, 5, 10), dt.date(2027, 6, 18)))
        self.assertEqual(U.find_range("21–25 June 2027"), (dt.date(2027, 6, 21), dt.date(2027, 6, 25)))
        self.assertEqual(U.find_range("January 31 to February 5, 2027"), (dt.date(2027, 1, 31), dt.date(2027, 2, 5)))

    def test_deadline(self):
        self.assertEqual(U.find_deadline("Workshop June 21-25, 2027. Registration deadline: February 1, 2027."), dt.date(2027, 2, 1))
        self.assertEqual(U.find_deadline("Applications for both close on 31 January 2027."), dt.date(2027, 1, 31))
        self.assertIsNone(U.find_deadline("Held on 3 March 2027."))


class Fields(unittest.TestCase):
    def test_format(self):
        self.assertEqual(U.detect_format("The meeting will be hybrid."), "hybrid")
        self.assertEqual(U.detect_format("Held online via Zoom."), "online")
        self.assertEqual(U.detect_format("An in-person workshop."), "in person")
        self.assertIsNone(U.detect_format("A workshop in Rome."))

    def test_fee(self):
        self.assertIn("EUR 150", U.detect_fee("The registration fee is EUR 150 for students."))
        self.assertTrue(U.detect_fee("There is no registration fee.").startswith("Free"))
        self.assertIsNone(U.detect_fee("Fees will be announced."))

    def test_funding_and_who(self):
        self.assertIn("stipend", U.detect_funding("The position comes with a monthly stipend of 2000."))
        self.assertEqual(U.detect_who("Master's students and PhD students are welcome. Open to all nationalities."), ("yes", "yes"))
        self.assertEqual(U.detect_who("UK students only."), (None, "limited"))


class Sources(unittest.TestCase):
    def setUp(self):
        self._get = U.get
        U.get = fake_get

    def tearDown(self):
        U.get = self._get

    def test_inspire_conferences(self):
        items = U.src_inspire_conferences(TODAY)
        self.assertEqual(len(items), 1)  # solar meeting dropped
        it = items[0]
        self.assertEqual(it["type"], "workshop")
        self.assertIn("waveform", it["topics"])
        self.assertEqual(it["region"], "Asia")
        self.assertEqual(it["url"], "https://example.org/wf2027")

    def test_inspire_jobs(self):
        items = U.src_inspire_jobs(TODAY)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "phd")
        self.assertEqual(items[0]["deadline"], "2027-01-31")
        self.assertIn("early", items[0]["topics"])
        self.assertEqual(items[0]["url"], "https://inspirehep.net/jobs/3237208")

    def test_hyperspace_phd(self):
        items = U.src_hyperspace_phd(TODAY)
        prague = items[0]
        self.assertEqual(prague["deadline"], "2027-01-15")
        self.assertEqual(prague["country"], "Czechia")
        self.assertEqual(prague["region"], "Europe")
        self.assertEqual(prague["url"], "https://www.mff.cuni.cz/en/physicsphd/f1/program-overview")
        self.assertEqual(items[1]["deadline"], "2027-01-04")

    def test_hyperspace_deadline_from_post_page(self):
        # The feed leaves the deadline out; it is read from the announcement's own page.
        items = U.src_hyperspace_phd(TODAY)
        aei = [i for i in items if i["location"] == "Potsdam"][0]
        self.assertEqual(aei["deadline"], "2027-01-04")
        self.assertEqual(aei["url"], "https://www.example.org/phd-call")
        self.assertEqual(U.deadline_from_post("<p><b>Deadline:</b> 2027-02-15</p>"), dt.date(2027, 2, 15))

    def test_hyperspace_conf(self):
        items = U.src_hyperspace_conferences(TODAY)
        self.assertEqual(len(items), 2)  # postdoc ad skipped
        syn, school = items
        self.assertEqual((syn["start"], syn["end"], syn["deadline"]), ("2027-05-10", "2027-06-18", "2027-01-31"))
        self.assertEqual(syn["url"], "https://www.ggi.infn.it/single-workshop.php?id=574")
        self.assertEqual(school["type"], "school")
        self.assertEqual((school["start"], school["deadline"]), ("2027-06-21", "2027-02-01"))

    def test_lisa(self):
        items = U.src_lisa_conferences(TODAY)
        amaldi = items[0]
        self.assertEqual(amaldi["title"], "17th Amaldi Conference on Gravitational Waves")
        self.assertEqual((amaldi["start"], amaldi["end"]), ("2027-06-21", "2027-06-26"))
        self.assertEqual(amaldi["location"], "Görlitz")
        self.assertEqual(amaldi["country"], "Germany")


class Cleanup(unittest.TestCase):
    def test_broken_rss_falls_back(self):
        bad = (b'<rss><channel><item><title>PhD in GW &amp; BHs</title><link>https://x.org/a</link>'
               b'<description><![CDATA[<p>Apply <b>here</p>]]></description></item>'
               b'<item><title>Bad <i>tag</b></title><link>https://x.org/b</link></item></channel></rss>')
        got = list(U.parse_rss(bad))
        self.assertEqual([g["link"] for g in got], ["https://x.org/a", "https://x.org/b"])
        self.assertEqual(got[0]["title"], "PhD in GW & BHs")

    def test_lisa_titles(self):
        self.assertEqual(U.lisa_title("2nd ET Workshop for Early Career Researchers, 15 to 19 February 2027, Amsterdam"),
                         ("2nd ET Workshop for Early Career Researchers", "Amsterdam", ""))
        name, city, _ = U.lisa_title("Meeting on three-body interactions in gravitational wave astrophysics, March 12 2027 in London")
        self.assertEqual((name, city), ("Meeting on three-body interactions in gravitational wave astrophysics", "London"))

    def test_places(self):
        self.assertEqual(U.split_place("Open Quantum Universe, University Park, PA, USA"),
                         ("Open Quantum Universe", "University Park, PA", "USA"))
        self.assertEqual(U.tidy_title("34th Texas Symposium on Relativistic Astrophysics in Melbourne", ""),
                         ("34th Texas Symposium on Relativistic Astrophysics", "Melbourne"))

    def test_same_event(self):
        ev = lambda t, s=None, k="conference": {"type": k, "title": t, "start": s}
        self.assertTrue(U.same_event(ev("The School on Gravity: From Commotion to Locomotion", "2027-06-21", "school"),
                                     ev("School on Gravity: from commotion to locomotion", "2027-06-21", "school")))
        self.assertTrue(U.same_event(ev("Cosmology 100 Years After Lemaître (IAU Focus Meeting 6)", "2027-08-11"),
                                     ev("Cosmology 100 Years After Lemaitre's Expanding Universe")))
        self.assertTrue(U.same_event(ev("Les Houches / MaNiTou Summer School: Gravitational Wave Physics and Astronomy", "2027-07-04", "school"),
                                     ev("2027 Summer School on Gravitational Waves, Les Houches", "2027-07-05", "school")))
        self.assertFalse(U.same_event(ev("Black Holes III", "2027-08-23"), ev("XIX Black Holes Workshop", None, "workshop")))
        self.assertFalse(U.same_event(ev("Gravitational waves summer school", "2027-06-01", "school"),
                                      ev("Gravitational waves summer school", "2027-09-01", "school")))
        self.assertFalse(U.same_event(ev("PhD positions in gravitational physics", None, "phd"),
                                      ev("PhD position in gravitational physics", None, "phd")))
        ph = lambda t, d: {"type": "phd", "title": t, "deadline": d, "location": "Prague"}
        self.assertTrue(U.same_event(ph("PhD positions in theory and observations (astrophysics, cosmology, gravity)", "2027-01-15"),
                                     ph("PhD positions in theory and observations", "2027-01-15")))
        self.assertFalse(U.same_event(ph("PhD positions in theory and observations", "2027-01-15"),
                                      ph("PhD positions in theory and observations", "2027-03-01")))
        self.assertFalse(U.same_event({"type": "phd", "title": "PhD positions in Theoretical Particle Physics", "deadline": "2027-01-31"},
                                      {"type": "phd", "title": "KSETA Europe: PhD positions in theoretical and experimental (astro-)particle physics and enabling technologies", "deadline": "2027-01-31"}))


class NewSources(unittest.TestCase):
    def setUp(self):
        self.old = (U.get, U.utc_hour)
        U.get, U.utc_hour = fake_get, lambda: 1
        U._ROBOTS.clear()

    def tearDown(self):
        U.get, U.utc_hour = self.old
        U._ROBOTS.clear()

    def test_jobsac(self):
        items = U.src_jobsac(TODAY)
        self.assertEqual([i["url"] for i in items], ["https://www.jobs.ac.uk/job/AAA001/phd-studentship-pta"])
        self.assertEqual(items[0]["deadline"], "2027-01-31")
        self.assertIn("pta", items[0]["topics"])
        self.assertTrue(U.is_funded(items[0]))

    def test_ictp(self):
        items = U.src_ictp(TODAY)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual((it["type"], it["start"], it["end"]), ("school", "2027-06-14", "2027-06-25"))
        self.assertEqual(it["title"], "School on Numerical Relativity and Gravitational Waves")
        self.assertIn("nr", it["topics"])
        self.assertTrue(it["students"])

    def test_ictp_waits_for_visit_hours(self):
        U.utc_hour = lambda: 12
        with self.assertRaises(U.Skipped):
            U.src_ictp(TODAY)

    def test_robots_respected(self):
        U.get = lambda url: b"User-agent: *\nDisallow: /\n" if url.endswith("robots.txt") else fake_get(url)
        with self.assertRaises(U.Skipped):
            U.src_jobsac(TODAY)

    def test_new_topics(self):
        self.assertIn("mma", U.topics_for("Kilonova follow-up and multi-messenger astronomy"))
        self.assertIn("ns", U.topics_for("Neutron star equation of state"))
        self.assertNotIn("bh", U.topics_for("Neutron star equation of state"))


class Flags(unittest.TestCase):
    def test_funded(self):
        self.assertTrue(U.is_funded({"funding": "Four years: UK tuition fees and tax-free stipend"}))
        self.assertTrue(U.is_funded({"fee": "Free, according to the announcement"}))
        self.assertFalse(U.is_funded({"funding": "None mentioned; participants book their own accommodation"}))
        self.assertFalse(U.is_funded({"funding": "Covered for CNRS staff and CNRS-contract students"}))
        self.assertFalse(U.is_funded({"fee": "EUR 450"}))

    def test_students(self):
        self.assertTrue(U.detect_students("EUR 200; students EUR 150 until 1 Mar"))
        self.assertTrue(U.detect_students("PhD and master's students are welcome to apply."))
        self.assertFalse(U.detect_students("Invited talks on lattice QCD."))

    def test_city(self):
        self.assertEqual(U.clean_city("Boltzmannstr. 2, 85748 Garching"), "Garching")
        self.assertEqual(U.clean_city("Bangkok"), "Bangkok")

    def test_hep_dropped(self):
        self.assertTrue(U.HEP_RE.search("The 60th Fermilab Users and Affiliates Meeting"))
        self.assertFalse(U.topics_for("17th Pisa Meeting on Advanced Detectors"))


class EndToEnd(unittest.TestCase):
    def test_main(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "data").mkdir()
            shutil.copy(Path(__file__).parent.parent / "data" / "manual.json", tmp / "data" / "manual.json")
            old = (U.get, U.MANUAL, U.OUT, U.FEED)
            U.get, U.MANUAL, U.OUT, U.FEED = fake_get, tmp / "data" / "manual.json", tmp / "data" / "listings.json", tmp / "feed.xml"
            real_date = U.dt.date

            class FixedDate(real_date):
                @classmethod
                def today(cls):
                    return TODAY
            U.dt.date = FixedDate
            old_hour = U.utc_hour
            U.utc_hour = lambda: 1
            U._ROBOTS.clear()
            try:
                U.main()
                doc = json.loads(U.OUT.read_text())
                feed = U.ET.fromstring(U.FEED.read_bytes())
            finally:
                U.dt.date = real_date
                U.utc_hour = old_hour
                U.get, U.MANUAL, U.OUT, U.FEED = old
            feed_items = feed.findall("./channel/item")
            self.assertTrue(feed_items)
            self.assertTrue(all(i.findtext("link").startswith("https://") for i in feed_items))
            items = doc["items"]
            urls = [i["url"] for i in items]
            self.assertEqual(len(urls), len(set(U.norm_url(u) for u in urls)), "duplicate URLs")
            titles = [i["title"] for i in items]
            self.assertFalse(any("closed already" in t for t in titles), "expired item kept")
            # GGI programme appears once (manual wins over the two feeds)
            self.assertEqual(sum("Synergies" in t for t in titles), 1)
            self.assertEqual(next(i for i in items if "Synergies" in i["title"])["origin"], "manual")
            self.assertTrue(all(s["ok"] for s in doc["sources"]))
            deadlines = [i["deadline"] or "9999" for i in items]
            self.assertEqual(deadlines, sorted(deadlines))
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
