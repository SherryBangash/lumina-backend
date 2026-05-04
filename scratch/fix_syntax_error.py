import os

file_path = r'f:\pro\frontend\src\app\(dashboard)\seller\orders\page.tsx'

with open(file_path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Let's find the line with ");" around 549
# And the line with "</>" around 550

target_idx = -1
for i, line in enumerate(lines):
    if i > 540 and ");" in line:
        target_idx = i
        break

if target_idx != -1:
    print(f"Found target at {target_idx}")
    # Replace ");" with ");\n                                        })()}"
    lines[target_idx] = lines[target_idx].replace(");", ");\n                                        })()}")
    
    with open(file_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    print("Fixed syntax error")
else:
    print("Could not find target")
