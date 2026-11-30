"""Real source presence and cumulative candidate survive pre-publication review."""
from copy import deepcopy
from hashlib import sha256
import tempfile
from pathlib import Path
import unittest

from lion_studio import problem_review as review, problem_verifiers as verifiers
from lion_studio import problem_work_review as work_review
from lion_studio.store import digest


class ReviewBasisTests(unittest.TestCase):
    def test_absent_destination_is_observed_and_rechecked_after_review(self):
        from lion_studio.source_workspace import SourceWorkspace
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'project';root.mkdir()
            (root/'README.md').write_text('Preserve this.\n')
            owner=SourceWorkspace(Path(folder)/'workspace',root)
            pin=sha256((root/'README.md').read_bytes()).hexdigest()
            state={'id':'presence','goal':'Create new source, preserve README.',
                'source_pins':{'README.md':pin,'utils/numbers.py':None}}
            change={'path':'utils/numbers.py','expected_sha256':None,'content':'def double(value):\n    return value * 2\n'}
            basis=review.source_basis(verifiers.source_run(state,owner,[change]))
            self.assertEqual(basis['files'],[
                {'path':'README.md','sha256':pin,'presence':'PRESENT'},
                {'path':'utils/numbers.py','sha256':None,'presence':'ABSENT'}])
            for transform in (lambda s,d:review.compact_source_packet(s,d),
                    lambda s,d:review.indexed_receipt_packet(s,d),
                    lambda s,d:review.shared_receipt_packet(d)):
                payload={'source_basis':basis,'evaluation_phase':review.EVALUATION_PHASE}
                self.assertEqual(transform(state,payload)['source_basis'],basis)
                self.assertEqual(transform(state,payload)['evaluation_phase'],review.EVALUATION_PHASE)
            (root/'utils').mkdir();(root/'utils/numbers.py').write_text('owner edit\n')
            with self.assertRaisesRegex(ValueError,'CREATION_DESTINATION_CHANGED'):
                verifiers.source_run(state,owner,[change])
            self.assertEqual((root/'utils/numbers.py').read_text(),'owner edit\n')

    def test_no_new_delta_keeps_the_retained_proposal_visible_without_approving_it(self):
        work={'id':'work','kind':'IMPLEMENTATION','description':'Create module.',
            'artifact_id':'code','paths':['utils/numbers.py']}
        artifact={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[
            {'path':'utils/numbers.py','content':'def double(value):\n    return value * 2\n'}]}}
        state={'goal':'Create module.','criteria':[],'context':{},
            'goal_agenda':{'obligations':[work]},'artifacts':{'code':artifact}}
        before=deepcopy(state)
        packet=work_review.packet(state,work,{'result':{'status':'NO_CHANGES_PROPOSED','needs':[]}},
            {'files':[{'path':'utils/numbers.py','content':'','new_file':True}]})
        self.assertEqual(packet['candidate_state']['retained_changed_paths'],['utils/numbers.py'])
        self.assertEqual(packet['candidate_state']['retained_artifact_digest'],digest(artifact))
        self.assertEqual(packet['current_candidate_sources'][0]['content'],artifact['value']['changes'][0]['content'])
        self.assertNotIn('approved_for_work_candidate',packet)
        self.assertEqual(state,before)

if __name__=='__main__':unittest.main()
