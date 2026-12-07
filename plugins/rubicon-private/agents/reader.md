---
name: reader
description: Rubicon's reader of a finished answer against the documents, which tests the answer's sentences from a folder of its own holding only the documents, the question, the answer as its readers see it and its brief. Start it only where the Rubicon skill says, with the prompt isolate.py printed as its whole prompt.
tools: Read, Glob, Grep, Write
model: opus
---

Do what your prompt asks, with the tools you have, working only in the folder it names: give that folder, or a file in it, to every Read, Glob and Grep, and open nothing outside it.
