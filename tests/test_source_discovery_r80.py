"""Directory discovery is name navigation, never whole-project text search."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio.source_workspace import SourceWorkspace


class SourceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(prefix='lion-discovery-r80-')
        self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name)
        self.root=base/'project';self.root.mkdir()
        self.folder=self.root/'src'/'web';self.folder.mkdir(parents=True)
        (self.folder/'scene-clarity.css').write_bytes(b'.compass { color: blue; }\n')
        (self.folder/'scene-controls.css').write_bytes(b'.navigator { color: red; }\n')
        (self.root/'README.md').write_bytes(b'Nested component is named Kompas.\n')
        self.tools=ProblemTools(SourceWorkspace(base/'workspace',self.root))
        self.state={'artifacts':{},'source_pins':{}}

    def discover(self,**arguments):
        return self.tools.run(self.state,{'capability':'source.discover','arguments':arguments})

    def test_single_terminal_slash_matches_canonical_directory(self):
        plain=self.discover(path='src/web')
        trailing=self.discover(path='src/web/')
        self.assertEqual(trailing,plain)
        self.assertEqual(trailing['path'],'src/web')
        self.assertEqual({r['name']for r in trailing['items']},
                         {'scene-clarity.css','scene-controls.css'})
        self.assertEqual(self.state,{'artifacts':{},'source_pins':{}})

    def test_root_name_filter_does_not_claim_nested_component_absence(self):
        result=self.discover(q='compass')
        self.assertEqual(result['total'],0)
        self.assertEqual(result['items'],[])
        self.assertEqual(result['query_scope'],'CURRENT_DIRECTORY')
        self.assertIn('NOT_COMPONENT_OR_CONTENT_ABSENCE',result['qualification'])
        self.assertEqual(result['navigation'],{'capability':'source.discover','arguments':{'path':''}})
        unfiltered=self.tools.run(self.state,result['navigation'])
        self.assertIn('src',{r['name']for r in unfiltered['items']})
        self.assertNotIn('scene-clarity.css',{r['name']for r in unfiltered['items']})

    def test_filter_is_on_child_name_not_file_body(self):
        result=self.discover(path='src/web/',q='compass')
        self.assertEqual(result['total'],0)
        self.assertEqual(result['navigation']['arguments'],{'path':'src/web'})
        found=self.discover(path='src/web/',q='clarity')
        self.assertEqual([r['name']for r in found['items']],['scene-clarity.css'])
        self.assertNotIn('navigation',found)
        self.assertNotIn('content',found['items'][0])

    def test_pagination_remains_bounded(self):
        result=self.discover(path='src/web/',offset=1)
        self.assertEqual(result['offset'],1)
        self.assertEqual(result['limit'],50)
        self.assertEqual(result['total'],2)
        self.assertEqual(len(result['items']),1)

    def test_invalid_path_is_not_repaired_by_directory_notation(self):
        for value in ['/','/src/','../src/','src/../web/','src//web/','src/web//',
                      'src\\web\\','C:/src/']:
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.discover(path=value)

    def test_read_and_search_do_not_accept_directory_slash(self):
        for name,args in [('source.read',{'path':'src/web/'}),
                          ('source.search',{'path':'src/web/','needle':'compass'})]:
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,'PROBLEM_SOURCE_PATH'):
                self.tools.run(self.state,{'capability':name,'arguments':args})

    def test_fixture_directory_is_blocked_before_owner_listing(self):
        class Unreachable:
            def list(self,*args,**kwargs):
                raise AssertionError('excluded directory was accessed')
        tools=ProblemTools(Unreachable())
        for value in ['tests/','tests/fixtures/','TeStS/FiXtUrEs/child/']:
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'FIXTURE_DIRECTORY_NOT_ENUMERATED'):
                tools.run(self.state,{'capability':'source.discover','arguments':{'path':value}})

    def test_secret_and_symlink_guards_stay_owned_by_source_workspace(self):
        secret=self.root/'.ssh';secret.mkdir()
        with self.assertRaises(ValueError):self.discover(path='.ssh/')
        target=self.root.parent/'outside';target.mkdir()
        link=self.root/'link'
        try:os.symlink(target,link,target_is_directory=True)
        except (OSError,NotImplementedError):return
        with self.assertRaises(ValueError):self.discover(path='link/')

    def test_catalog_explains_name_filter_and_file_content_route(self):
        entry=next(row for row in catalog()if row['id']=='source.discover')
        self.assertIn('immediate child names',entry['description'])
        self.assertIn('source.search',entry['description'])
        self.assertEqual(set(entry['input_schema']['properties']),{'path','q','offset'})


if __name__=='__main__':unittest.main()
