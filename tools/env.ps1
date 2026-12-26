$names = foreach ($line in Get-Content -Encoding UTF8 "$PSScriptRoot\..\.env") {
    if ($line -match '^\s*([A-Za-z_]\w*)\s*=\s*(.+?)\s*$') {
        Set-Item "env:$($Matches[1])" $Matches[2]
        $Matches[1]
    }
}
"set $($names -join ', ')"
