param([Parameter(Mandatory)][string]$Run)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$root = [IO.Path]::GetFullPath($Run)
function Save-GripBoard([string]$Name,[int]$Cols,[int]$W,[int]$H,[array]$Items) {
    $rows = [int][math]::Ceiling($Items.Count/$Cols)
    $canvas = [Drawing.Bitmap]::new(($W+12)*$Cols+12,($H+44)*$rows+12)
    $graph = [Drawing.Graphics]::FromImage($canvas)
    $graph.Clear([Drawing.Color]::FromArgb(20,26,35))
    $font = [Drawing.Font]::new('Segoe UI',11)
    $graph.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
    $graph.PixelOffsetMode = [Drawing.Drawing2D.PixelOffsetMode]::Half
    $graph.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    for($i=0;$i -lt $Items.Count;$i++) {
        $pair = $Items[$i].Split('|')
        $x = 12+($i%$Cols)*($W+12)
        $y = 12+[int][math]::Floor($i/$Cols)*($H+44)
        $graph.DrawString($pair[1],$font,[Drawing.Brushes]::AliceBlue,$x,$y)
        $dst = [Drawing.Rectangle]::new($x,($y+24),$W,$H)
        if($pair[0] -eq 'missed') {
            $reply = Get-Content -LiteralPath "$root/missed/reply.json" -Raw | ConvertFrom-Json
            $pic = [Drawing.Bitmap]::new(32,32)
            foreach($pt in $reply.data.probes) {
                $color = if (!$pt.domain) { [Drawing.Color]::Black } elseif ($pt.values.hit -eq 1) {
                    [Drawing.Color]::White } else { [Drawing.Color]::OrangeRed }
                $pic.SetPixel([int][math]::Floor($pt.xy[0]/16),31-[int][math]::Floor($pt.xy[1]/16),$color)
            }
        } else {
            $pic = [Drawing.Bitmap]::new((Join-Path $root ($pair[0]+'.png')))
        }
        $src = if ($Name -eq 'grip') { [Drawing.Rectangle]::new(0,374,512,128) }
               elseif ($Name -eq 'chips') { [Drawing.Rectangle]::new(0,0,92,92) }
               else { [Drawing.Rectangle]::new(0,0,$pic.Width,$pic.Height) }
        $graph.DrawImage($pic,$dst,$src,[Drawing.GraphicsUnit]::Pixel)
        $pic.Dispose()
    }
    $dest = Join-Path $root ($Name+'.png')
    if(Test-Path -LiteralPath $dest){throw 'board already exists'}
    $canvas.Save($dest,[Drawing.Imaging.ImageFormat]::Png)
    $graph.Dispose(); $font.Dispose(); $canvas.Dispose()
}
Save-GripBoard 'grip' 3 416 104 @(
    'before/baseline|B0   Program baseline   /   3 mm','before/add|Local add   /   includes forbidden marks','before/erase|Local erase',
    'before/contact|Contact faces','before/guard|Upstream guard','before/weight|Final   /   strength 1',
    'zero/weight|Strength 0','half/weight|Strength 0.5','hard/weight|Falloff 0 mm',
    'noAdd/weight|No add','noErase/weight|No erase','alpha/weight|A   /   private edits',
    'after/baseline|B1   /   3 mm','after/weight|B1   /   verified local marks','noGuard/weight|B1   /   guard removed, leak control'
)
Save-GripBoard 'signals' 4 278 278 @(
    'before/seam|B0   /   original groove','after/seam|B1   /   new groove','moved/seam|B1   /   shield moved away','after/concavity|B1   /   concave ridges',
    'after/ao|B1   /   AO in scope','after/neighbour_occlusion|Shield rays','after/hit|Primary hit domain','missed|Primary miss in red   /   32 x 32',
    'before/drain|B0   /   drainage','after/source|B1   /   lip','after/drain|B1   /   protected stop','rotated/drain|B1   /   Y +25 degrees',
    'noGuard/drain|Guard removed','gravity/drain|Gravity reversed','side/drain|Source moved','disconnected/drain|Split surface',
    'amount/drain|Amount 0.45','peak/drain|Peak 0.4','threshold/drain|Threshold 0.72','jitter/drain|Lateral perturbation 0.18'
)
Save-GripBoard 'chips' 4 205 205 @(
    'before/bare|B0   /   exposed','before/lift|Paint-side edge','before/rust|Wet oxidation','noRust/rust|Oxidation off',
    'gray/bare|Uniform 0.5','gray/lift|No edge in uniform field','dry/rust|Dry surface','off/bare|All off'
)
