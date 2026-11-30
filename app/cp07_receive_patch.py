"""Exact SHA-pinned HF02 patch: verify composer before click; wait for normal artifacts.
Refusals/approval requests remain terminal; no resend or provider switching.
"""
import hashlib
BASE_ENGINE='745c3766c1d4d5e7b87d6279e5b546d9849a91c4c208c489070e824ae0c02866'
BASE_NATIVE='11230113d9e066ef0368a1d4a5dd3550c07b0c13f177753c9b3afc3423f26674'
NEW_ENGINE='38d008a193d1215ed279a535c012b483ff8336e3d9bcd437dfa46064f1df2677'
NEW_NATIVE='2f5bd283b8df259177ddf4b478716affb4e2e13cc8beab02dd8e8de70b41f39c'
def sha(raw):return hashlib.sha256(raw).hexdigest()

def replace(raw,old,new,*,crlf=False):
    def enc(s):return (s.replace('\n','\r\n') if crlf else s).encode('utf-8')
    a,b=enc(old),enc(new)
    if raw.count(a)!=1:raise ValueError('CP07_RECEIVE_PATCH_ANCHOR')
    return raw.replace(a,b)

def engine_patch(raw):
    if sha(raw)!=BASE_ENGINE:raise ValueError('CP07_ENGINE_BASELINE_HASH')
    raw=replace(raw,'            res = self._click_send()\n            if res == "clicked":', '''            res = self._click_send_exact(prompt) if single_attempt else self._click_send()
            if single_attempt and res == "prompt-mismatch":
                return res
            if res == "clicked":''',crlf=True)
    raw=replace(raw,'    def _click_send(self) -> str:', '''    def _click_send_exact(self, prompt: str) -> str:
        # Check the complete composer value and click in the same JS execution.
        # Single-attempt native text only; legacy media/chat path unchanged.
        script = (
            "(function(expected){var ta=document.querySelector('textarea');"
            "if(!ta || document.activeElement!==ta || ta.value!==expected)"
            "return 'prompt-mismatch';"
            "return " + self._CLICK_SEND_JS + ";})(" + json.dumps(prompt) + ")"
        )
        try:
            return str(self.page.js(script))
        except Exception:
            return "error"

    def _click_send(self) -> str:''',crlf=True)
    if sha(raw)!=NEW_ENGINE:raise ValueError('CP07_ENGINE_OUTPUT_HASH')
    compile(raw,'engine.py','exec')
    return raw

def native_patch(raw):
    if sha(raw)!=BASE_NATIVE:raise ValueError('CP07_NATIVE_BASELINE_HASH')
    raw=replace(raw,"    if engine._send(prompt, single_attempt=True) != 'clicked':\n        raise ValueError('ARTIFACT_SEND_UNCERTAIN')",'''    sent = engine._send(prompt, single_attempt=True)
    if sent == 'prompt-mismatch':
        raise ValueError('ARTIFACT_PROMPT_MISMATCH')
    if sent != 'clicked':
        raise ValueError('ARTIFACT_SEND_UNCERTAIN')''')
    raw=replace(raw,"    deadline=clock()+timeout; thread=''; signature=None; stable=clock(); next_progress=0", "    deadline=clock()+timeout; thread=''; signature=None; stable=clock(); next_progress=0; saw_text=False")
    raw=replace(raw,"        texts=s.get('texts',[]); links=s.get('links',[]); cards=s.get('cards',0)","        texts=s.get('texts',[]); links=s.get('links',[]); cards=s.get('cards',0)\n        saw_text = saw_text or bool(texts)")
    raw=replace(raw,"        if texts and clock()-stable>=45:raise ValueError('ARTIFACT_EXPECTED_FILE_NOT_FOUND')\n    raise ValueError('ARTIFACT_RESPONSE_TIMEOUT')",'''        # A non-refusal text bubble may precede a document by several minutes.
        # Observe only within the original bounded deadline; never resend.
    raise ValueError('ARTIFACT_EXPECTED_FILE_NOT_FOUND' if saw_text else 'ARTIFACT_RESPONSE_TIMEOUT')''')
    if sha(raw)!=NEW_NATIVE:raise ValueError('CP07_NATIVE_OUTPUT_HASH')
    compile(raw,'hf16_native_artifacts.py','exec')
    return raw
