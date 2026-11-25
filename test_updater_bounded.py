import unittest,subprocess
from pathlib import Path
from driver_state import powershell

class BoundedHelperTests(unittest.TestCase):
    def run_helper(self,mode):
        script = r"""
function Get-AuthenticodeSignature { param($LiteralPath) @{Status='Valid';SignerCertificate=@{Subject='CN=Nefarius Software Solutions e.U.'}} }
function Start-Process {
 param($FilePath,$ArgumentList,$WindowStyle,[switch]$PassThru)
 if ($ArgumentList[0] -ne '--uninstall') { throw 'wrong operation' }
 $p=[pscustomobject]@{Handle=1;ExitCode=200;Count=0}
 $p | Add-Member ScriptMethod WaitForExit { param($ms) $this.Count++; if ($env:DS5_TEST_MODE -eq 'success') { return $true }; return $this.Count -gt 1 }
 $p | Add-Member ScriptMethod Kill { if($env:DS5_TEST_MODE -eq 'kill_failure'){throw 'denied'}; Write-Output 'owned-child-killed' }
 return $p
}
"""
        script += "$env:DS5_TEST_MODE='"+mode+"'; & '"+str(Path('vendor/disable-updater-bounded.ps1').resolve()).replace("'","''")+"' -UpdaterPath 'C:\\mock\\nefarius_HidHide_Updater.exe'; exit $LASTEXITCODE"
        # Windows PowerShell errors may use the local code page even when the
        # Python test runner has UTF-8 mode enabled. Preserve the exit-code test
        # and readable ASCII diagnostics without an uncaught reader-thread error.
        return subprocess.run([powershell(),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-Command',script],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=15,creationflags=0x08000000)
    def test_success_does_not_kill(self):
        r=self.run_helper('success');self.assertEqual(r.returncode,200,r.stderr);self.assertNotIn('owned-child-killed',r.stdout)
    def test_timeout_kills_owned_child(self):
        r=self.run_helper('timeout');self.assertEqual(r.returncode,1460,r.stderr);self.assertIn('owned-child-killed',r.stdout)
    def test_kill_failure_is_distinct(self):
        r=self.run_helper('kill_failure');self.assertEqual(r.returncode,1461,r.stderr)
