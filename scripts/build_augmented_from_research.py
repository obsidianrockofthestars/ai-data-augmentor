"""
One-time loader: writes data/augmented-companies.csv from the grounded research
pass performed on 2026-08-05 (5 parallel web-search agents, 10 companies each,
sources cited per row). This is the seed dataset for the assignment submission.

Re-running augmentation later (new companies, refreshed data) should go through
src/augment.py instead, which calls a live API + web search rather than this
static snapshot.
"""
import csv
import os

ROWS = [
    # company_name, location, phone, website, confidence, source_url, notes
    ("Patagonia", "Ventura, California, USA", "1-800-638-6464", "https://www.patagonia.com", "HIGH", "https://www.patagonia.com/contact-us.html", ""),
    ("The North Face", "Denver, Colorado, USA", "1-888-863-1968", "https://www.thenorthface.com", "HIGH", "https://www.thenorthface.com/help/contact-us.html", ""),
    ("REI Co-op", "Kent, Washington, USA", "1-800-426-4840", "https://www.rei.com", "HIGH", "https://www.rei.com/newsroom/contact-us", ""),
    ("Columbia Sportswear", "Portland, Oregon, USA (Cedar Mill/Washington County HQ campus)", "(503) 985-4000", "https://www.columbia.com", "MEDIUM", "https://www.bbb.org/us/or/portland/profile/retail-sportswear/columbia-sportswear-company-1296-69001089", ""),
    ("Arc'teryx", "North Vancouver, British Columbia, Canada", "1-866-458-2473", "https://arcteryx.com", "HIGH", "https://arcteryx.com/us/en/help", ""),
    ("Cotopaxi", "Salt Lake City, Utah, USA", "1-844-268-6729", "https://www.cotopaxi.com", "MEDIUM", "https://www.bbb.org/us/ut/salt-lake-city/profile/online-retailer/cotopaxi-1166-90028226", ""),
    ("Black Diamond Equipment", "Salt Lake City, Utah, USA", "1-800-775-5552", "https://blackdiamondequipment.com", "HIGH", "https://blackdiamondequipment.com/pages/contact", ""),
    ("Marmot", "Rohnert Park, California, USA", "1-888-357-3262", "https://www.marmot.com", "HIGH", "https://www.marmot.com/Support-Show?cfid=support", ""),
    ("Mountain Hardwear", "Richmond, California, USA", "1-877-927-5649", "https://www.mountainhardwear.com", "MEDIUM", "https://www.mountainhardwear.com/help-telephone.html", ""),
    ("Outdoor Research", "Seattle, Washington, USA", "1-855-967-8197", "https://www.outdoorresearch.com", "HIGH", "https://www.outdoorresearch.com/pages/contact", ""),

    ("prAna", "Carlsbad, California, USA", "(866) 915-6457", "https://www.prana.com", "HIGH", "https://www.bbb.org/us/ca/carlsbad/profile/yoga-supplies/prana-1126-15029448", ""),
    ("Kuhl", "Salt Lake City, Utah, USA", "1-888-218-3181", "https://www.kuhl.com", "HIGH", "https://www.kuhl.com/contact/", ""),
    ("Fjallraven", "Örnsköldsvik, Sweden (global HQ)", "(855) 996-3746", "https://www.fjallraven.com", "HIGH", "https://www.fjallraven.com/us/en-us/customer-service/contact/", "North America office in Louisville, Colorado"),
    ("Osprey Packs", "Cortez, Colorado, USA", "866-284-7830", "https://www.osprey.com", "HIGH", "https://www.osprey.com/contact-us", ""),
    ("Deuter", "Boulder, Colorado, USA (Deuter USA office)", "(303) 652-3102", "https://www.deuter.com/us-en", "MEDIUM", "https://outdoorindustry.org/press-release/deuter-ortovox-expand-u-s-footprint-with-new-boulder-headquarters/", "Global parent Deuter Sport HQ is Gersthofen, Germany"),
    ("Gregory Mountain Products", "Salt Lake City, Utah, USA", "1-855-475-1625", "https://www.gregory.com", "HIGH", "https://www.gregory.com/about-us.html", ""),
    ("Big Agnes", "Steamboat Springs, Colorado, USA", "(877) 554-8975", "https://www.bigagnes.com", "MEDIUM", "https://www.elliott.org/company-contacts/big-agnes-customer-service-contacts/", ""),
    ("NEMO Equipment", "Dover, New Hampshire, USA", "NOT FOUND", "https://www.nemoequipment.com", "LOW", "https://www.nemoequipment.com/pages/contact", "Phone number could not be verified; flagged for manual follow-up"),
    ("Therm-a-Rest", "Seattle, Washington, USA (Cascade Designs)", "(206) 505-9500", "https://www.thermarest.com", "MEDIUM", "https://en.wikipedia.org/wiki/Therm-a-Rest", ""),
    ("MSR", "Seattle, Washington, USA (Cascade Designs)", "(206) 505-9500", "https://www.msrgear.com", "MEDIUM", "https://en.wikipedia.org/wiki/Mountain_Safety_Research", "Mountain Safety Research"),

    ("Salomon", "Épagny-Metz-Tessy, France (global HQ)", "833-230-0292", "https://www.salomon.com", "MEDIUM", "https://gethuman.com/phone-number/Salomon-Sports", "US operations HQ: Ogden, Utah"),
    ("Merrell", "Rockford, Michigan, USA", "(800) 288-3124", "https://www.merrell.com", "MEDIUM", "https://www.merrell.com/US/en/content?caid=contact-information-20200330", ""),
    ("Keen", "Portland, Oregon, USA", "1-866-676-5336", "https://www.keenfootwear.com", "MEDIUM", "https://keen-footwear.pissedconsumer.com/customer-service.html", ""),
    ("Vasque", "Red Wing, Minnesota, USA", "+1 800-224-4453", "https://vasqueboots.com", "HIGH", "https://vasqueboots.com/faq-frequently-asked-questions/", ""),
    ("La Sportiva", "Boulder, Colorado, USA (North America HQ)", "(720) 259-0135", "https://www.lasportivausa.com", "HIGH", "https://www.lasportivausa.com/pages/about-us", "Global HQ: Ziano di Fiemme, Italy"),
    ("Scarpa", "Asolo, Italy (global HQ)", "1-303-998-2895", "https://us.scarpa.com", "MEDIUM", "https://us.scarpa.com/pages/contact", "Boulder, Colorado is the North America office"),
    ("Hoka", "Goleta, California, USA (Deckers Brands HQ)", "1-866-491-3125", "https://www.hoka.com", "HIGH", "https://www.deckers.com/contact", ""),
    ("Danner", "Portland, Oregon, USA", "(877) 432-6637", "https://www.danner.com", "HIGH", "https://support.danner.com/hc/en-us/p/contact", ""),
    ("Oboz Footwear", "Bozeman, Montana, USA", "(406) 522-0319", "https://obozfootwear.com", "HIGH", "https://obozfootwear.com/pages/about-us", ""),
    ("Smartwool", "Steamboat Springs, Colorado, USA", "1-888-879-9665", "https://www.smartwool.com", "HIGH", "https://www.smartwool.com/en-us/pages/contact-us", ""),

    ("Darn Tough", "Northfield, Vermont, USA", "(877) 327-6883", "https://darntough.com", "HIGH", "https://darntough.com/pages/contact-us", ""),
    ("Icebreaker", "Auckland, New Zealand", "1-888-530-0075", "https://www.icebreaker.com", "HIGH", "https://na.icebreaker.com/en-us/pages/help", ""),
    ("Rab", "Alfreton, Derbyshire, United Kingdom", "+44 (0) 1773 601870", "https://rab.equipment", "HIGH", "https://equipuk.com/locations", ""),
    ("Mountain Equipment", "Manchester, England, United Kingdom", "+44 161 366 5020", "https://www.mountain-equipment.com", "LOW", "https://www.pissedconsumer.com/company/mountain-equipment/customer-service.html", "Only found on a secondary/complaints directory, not the official site; treat as unverified"),
    ("Helly Hansen", "Oslo, Norway", "+47 21 05 02 57", "https://www.hellyhansen.com", "HIGH", "https://www.hellyhansen.com/our-offices", ""),
    ("Salewa", "Bolzano, Italy", "NOT FOUND", "https://www.salewa.com", "MEDIUM", "https://www.salewa.com/imprint", "Phone number could not be verified; flagged for manual follow-up"),
    ("Mammut", "Seon, Switzerland", "+41 (0) 62 769 81 81", "https://www.mammut.com", "HIGH", "https://www.mammut.com/us/en/legal/legal-notice", ""),
    ("Ortovox", "Taufkirchen, Germany", "+49 (0)89 666 74 0", "https://www.ortovox.com", "HIGH", "https://www.ortovox.com/us-en/imprint", ""),
    ("Klean Kanteen", "Chico, California, USA", "1-800-767-3173", "https://www.kleankanteen.com", "HIGH", "https://www.kleankanteen.com/pages/imprint", ""),
    ("Hydro Flask", "Bend, Oregon, USA", "1-888-584-9376", "https://www.hydroflask.com", "MEDIUM", "https://www.hydroflask.com/contact-us", ""),

    ("Nalgene", "Rochester, New York, USA", "1-844-625-4363", "https://nalgene.com", "HIGH", "https://nalgene.com/contact/", ""),
    ("CamelBak", "Petaluma, California, USA", "1-800-455-8203", "https://www.camelbak.com", "MEDIUM", "https://www.camelbak.com/contact", "CamelBak (Vista Outdoor/Revelyst) announced Feb 2024 it was closing the Petaluma office; current HQ city is unconfirmed as of this run"),
    ("Yeti", "Austin, Texas, USA", "1-833-225-9384", "https://www.yeti.com", "HIGH", "https://www.yeti.com/contact-us.html", ""),
    ("Stanley (Stanley 1913)", "Seattle, Washington, USA", "1-800-251-4535", "https://www.stanley1913.com", "HIGH", "https://www.stanley1913.com/pages/contact", "Name is ambiguous: this is the Stanley 1913 drinkware brand (PMI Worldwide), not Stanley Black & Decker's tool brand"),
    ("Leatherman", "Portland, Oregon, USA", "1-800-847-8665", "https://www.leatherman.com", "HIGH", "https://www.leatherman.com/customerservice-contactus.html", ""),
    ("Petzl", "Crolles, France", "+33 4 76 92 09 00", "https://www.petzl.com", "HIGH", "https://www.petzl.com/FR/en/legal", "US subsidiary Petzl America is HQ'd in Salt Lake City, UT, phone +1 801 926 1500"),
    ("Garmin", "Olathe, Kansas, USA", "1-913-397-8200", "https://www.garmin.com", "HIGH", "https://www.bbb.org/us/ks/olathe/profile/global-positioning-systems/garmin-international-inc-0714-97061335", "Primarily an electronics/GPS/wearables company; legal HQ is Schaffhausen, Switzerland, main US operating HQ is Olathe, KS"),
    ("Suunto", "Vantaa, Finland", "+358 9 875 870", "https://www.suunto.com", "HIGH", "https://us.suunto.com/pages/suunto-head-office", "Primarily a watch/dive-computer/electronics company that also sells outdoor sports gear"),
    ("Sonder", "San Francisco, CA, USA", "(617) 300-0956", "https://sonder.com", "LOW", "https://www.hoteldive.com/news/sonder-brand-acquired-travelai-curated-ai-enabled-guide/826224/",
     "Likely a mismatched entry on this list: 'Sonder' most prominently refers to Sonder Holdings Inc., a hospitality company (apartment-style hotels), not apparel/gear. That company is now DEFUNCT: Marriott terminated its partnership Nov 9 2025, Sonder ceased operations Nov 10 2025, filed bankruptcy ~Nov 13 2025, and in Jul 2026 a different company (TravelAI) bought only the brand name/domain and relaunched sonder.com as an unrelated product -- so the contact info at left will NOT reach an operating hospitality business, treat it as historical record only. Nearest real outdoor-gear match: Alpkit (UK) sells bikes under an in-house sub-brand called 'Sonder' (alpkit.com), HQ Newthorpe, Nottinghamshire UK, phone +44 1773 417007 -- not the same legal entity, but the closest thing to an actual apparel/gear company by this name. (Corrected 2026-08-05 -- a first pass wrongly left this row blank instead of surfacing this with caveats.)"),
    ("Backcountry", "Park City, Utah, USA", "1-801-204-4655", "https://www.backcountry.com", "HIGH", "https://www.backcountry.com/info/help-center", ""),
]


def main():
    out_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    out_path = os.path.join(out_dir, "augmented-companies.csv")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["company_name", "location", "phone", "website", "confidence", "source_url", "notes"])
        w.writerows(ROWS)
    print(f"Wrote {len(ROWS)} rows to {out_path}")


if __name__ == "__main__":
    main()
