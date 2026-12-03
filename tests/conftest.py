"""Test isolation: the automated tests never read the live Transfermarkt layer that the overnight importer keeps writing
(FU_TM_SNAPSHOT=off). Tests of that layer build their own fixed snapshot in a temporary directory."""
import os

os.environ.setdefault("FU_TM_SNAPSHOT", "off")
