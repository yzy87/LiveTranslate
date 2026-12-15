# 用法：check_deps.sh <資料夾>：列出該資料夾內 exe/dll 需要、但資料夾內沒有、也不是 Windows 內建的 DLL
d="$1"; missing=0
sys='^(kernel32|user32|advapi32|ws2_32|crypt32|shell32|ole32|oleaut32|gdi32|bcrypt|ntdll|shlwapi|version|winmm|dbghelp|psapi|iphlpapi|setupapi|secur32|nvcuda)\.dll$|^api-ms-win-'
for f in "$d"/*.exe "$d"/*.dll; do
  for dep in $(objdump -p "$f" 2>/dev/null | grep "DLL Name" | sed 's/.*DLL Name: //'); do
    low=$(echo "$dep" | tr 'A-Z' 'a-z')
    echo "$low" | grep -qE "$sys" && continue
    ls "$d" | tr 'A-Z' 'a-z' | grep -qx "$low" || { echo "缺少：$(basename "$f") → $dep"; missing=1; }
  done
done
[ $missing = 0 ] && echo "$d：依賴齊全"
