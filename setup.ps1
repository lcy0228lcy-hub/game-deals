# 게임 최저가 페이지 자동 설치 (Windows)
Set-Location -LiteralPath $PSScriptRoot
$repo = "game-deals"

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what 실패" } }
function Ensure($cmd, $id) {
    if (Get-Command $cmd -ErrorAction SilentlyContinue) { return }
    Write-Host "$cmd 설치 중..."
    winget install --id $id -e --source winget --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd 설치 후 창을 닫고 다시 실행하세요" }
}

try {
    if (-not (Test-Path ".github\workflows\update.yml")) { throw "압축을 모두 푼 폴더에서 실행하세요" }
    Ensure git Git.Git
    Ensure gh GitHub.cli

    gh auth status --hostname github.com *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "브라우저에서 GitHub 로그인을 해주세요."
        gh auth login --hostname github.com --git-protocol https --web --scopes workflow; Check "로그인"
    } else {
        gh auth refresh --hostname github.com --scopes workflow; Check "권한 추가"
    }
    gh auth setup-git; Check "git 설정"
    $user = gh api user -q .login; Check "계정 확인"
    $id = gh api user -q .id; Check "계정 확인"

    if (-not (Test-Path ".git")) { git init -b main; Check "git 초기화" }
    git config user.name $user
    git config user.email "$id+$user@users.noreply.github.com"
    git add fetch.py nintendo.json README.md site .github setup.ps1 setup.bat
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) { git commit -m "게임 최저가 페이지"; Check "저장" }

    gh repo view "$user/$repo" *> $null
    if ($LASTEXITCODE -ne 0) { gh repo create "$repo" --public; Check "저장소 만들기" }
    git remote get-url origin *> $null
    if ($LASTEXITCODE -ne 0) { git remote add origin "https://github.com/$user/$repo.git" }
    git push -u origin main; Check "업로드 (같은 이름의 저장소가 이미 있는지 확인하세요)"

    Write-Host "`nIsThereAnyDeal API 키를 붙여넣고 Enter (화면에 보이지 않는 것이 정상)"
    gh secret set ITAD_API_KEY --repo "$user/$repo"; Check "키 등록"

    gh api "repos/$user/$repo/pages" *> $null
    if ($LASTEXITCODE -ne 0) {
        gh api -X POST "repos/$user/$repo/pages" -f build_type=workflow *> $null; Check "Pages 켜기"
    } else {
        gh api -X PUT "repos/$user/$repo/pages" -f build_type=workflow *> $null; Check "Pages 설정"
    }

    Start-Sleep -Seconds 5
    gh workflow run update.yml --repo "$user/$repo"; Check "실행"
    Start-Sleep -Seconds 10
    $run = gh run list --repo "$user/$repo" --workflow update.yml --event workflow_dispatch --limit 1 --json databaseId -q ".[0].databaseId"
    gh run watch $run --repo "$user/$repo" --exit-status; Check "가격 수집"

    $url = "https://$user.github.io/$repo/"
    Write-Host "`n완료! 주소: $url"
    Start-Process $url
} catch {
    Write-Host "`n오류: $_" -ForegroundColor Red
}
