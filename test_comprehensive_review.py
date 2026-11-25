import copy,itertools,json,tempfile,unittest
from pathlib import Path
from feature_settings import FeatureStore
from presets import PresetStore
from session_settings import SessionStore
from test_handoff import preset
from windows_audio import _merge_session
from process_list import rank_audio

class ReviewTests(unittest.TestCase):
 def test_sessions_merge_independent_of_enumeration_order(self):
  for items in itertools.permutations([(None,8),(0.,6),(.5,2)]):
   rows={}
   for peak,ch in items:_merge_session(rows,42,peak,ch)
   self.assertEqual(rows[42],{'active':True,'peak':.5,'channels':8})
 def test_known_silent_overrides_unknown(self):
  for items in ((None,0.),(0.,None)):
   rows={}
   for peak in items:_merge_session(rows,42,peak,None)
   self.assertEqual(rank_audio([('game',42)],{'sessions':rows,'complete':True})[0][2],'silent')
 def test_invalid_version_files_remain_untouched(self):
  good_session=dict(version=1,settings=preset(6),sort='name',slot=0,details=False)
  docs=[(SessionStore,good_session),(PresetStore,{'version':4,'slots':[None]*12}),
        (FeatureStore,{'version':1,'games':{},'shortcut':{'enabled':False,'keys':'F13'}})]
  with tempfile.TemporaryDirectory() as tmp:
   for cls,doc in docs:
    for value in (True,1.0,'1',None,999):
     p=Path(tmp)/'settings.json';bad=copy.deepcopy(doc);bad['version']=value;p.write_text(json.dumps(bad));before=p.read_bytes()
     store=cls(p);self.assertIsNotNone(store.error,(cls,value))
     with self.assertRaises(ValueError):
      if cls is PresetStore:store.save(0,preset(6))
      else:store.save(doc)
     self.assertEqual(p.read_bytes(),before)
 def test_boolean_preset_index_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   store=PresetStore(Path(tmp)/'presets.json')
   for value in (True,False,1.0):
    with self.assertRaises(ValueError):store.save(value,preset(6))
if __name__=='__main__':unittest.main()
