"""Check versioned design snapshots, links and offline delivery, without a browser."""
import hashlib
import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
INDEX = DOCS / "00-version-history.md"
LEGACY = {
    "01-product-plan.md","02-core-mechanisms.md","03-schedule-and-inbox.md",
    "04-persona.md","05-local-release.md","06-frontend-standard.md",
    "07-conversation-proposal.md","references-digest.md","references-linger-comparison.md",
    "architecture.html",
}


class DocumentTests(unittest.TestCase):
    def test_registered_versions(self):
        records = re.findall(r"^\| \[.*?\]\(([^)]+)\) \| (\S+) \| .*?`([0-9a-f]{64})` \|$",INDEX.read_text(),re.M)
        visited = set()
        for link,version,digest in records:
            path = (DOCS/link).resolve()
            self.assertNotIn(path,visited)
            visited.add(path)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),digest,path)
            if path.name in LEGACY:
                continue
            self.assertRegex(version,r"^v\d+\.\d+\.\d+$")
            prefix = r"\d{2,}-" if path.suffix==".md" else ""
            self.assertRegex(path.stem,r"^"+prefix+r"[a-z0-9]+(?:-[a-z0-9]+)*-v\d+-\d+-\d+$")
            self.assertTrue(path.stem.endswith(version.replace(".","-")))
            data = path.read_text()
            self.assertIn(version,data)
            self.assertIn(INDEX.name,data)
            if path.suffix==".html":
                self.assertNotRegex(data,r'<(?:script|link|img|iframe)\b|@import|url\(\s*https?://')
                ElementTree.fromstring(re.search(r"<svg\b.*?</svg>",data,re.S).group())
                links = re.findall(r'href="([^"]+)"',data)
            else:
                links = re.findall(r'\]\(([^)]+)\)',data)
            for rel in links:
                if not rel.startswith(("https://","http://","#")):
                    self.assertTrue((path.parent/rel.split("#")[0]).is_file(),rel)
            if path.suffix==".html":
                candidates = [path.parent/rel for rel in links if rel.endswith("-"+path.stem+".md")]
                self.assertEqual(len(candidates),1,path)
                other = candidates[0]
                self.assertIn(path.name,other.read_text())
                self.assertIn(version,other.read_text())
        files = set(DOCS.rglob("*.md")) | set((ROOT/"diagrams").rglob("*.html"))
        self.assertEqual(files-{INDEX},visited)
        self.assertTrue(LEGACY.issubset({p.name for p in visited}))
        current = INDEX.read_text().split("## 文件基线")[0]
        links = re.findall(r"\]\(([^)]+-v\d+-\d+-\d+\.(?:html|md))\)",current)
        self.assertEqual(len(links),2)
        for link in links:
            file = Path(link).name
            self.assertIn((DOCS/link).resolve(),visited)
            self.assertIn(file, (ROOT/"README.md").read_text())
