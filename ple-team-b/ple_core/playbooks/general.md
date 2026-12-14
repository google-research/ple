## How to work (every task)

1. **Read everything first.** List the project files (`find . -type f | head -200`), read the task's input documents, and note every deliverable the task names: file path, format, and what it must contain.
2. **Write down the basis of design** before calculating: governing codes and editions, loads or demands, material properties, assumptions. State each assumption plainly; never invent project data you could read from a file.
3. **Compute with code, not by hand.** Write a small Python script for every calculation, keep units explicit, and print intermediate values. Re-run it after every change.
4. **Check like a reviewer.** Do the numbers have the right order of magnitude? Are units consistent? Is every code clause you cite real and relevant? Does every requirement in the task have an answer?
5. **Deliver exactly what was asked:** the right path, the right format, the right name. Prefer formats the graders read directly: .md/.txt/.csv/.json, .docx/.xlsx, or .pdf.
6. **Finish with a clear summary:** each deliverable, where it is, the key results with units, and any assumptions or open items.
