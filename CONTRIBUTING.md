# Contributing

Questions, wrong results and ideas: open an
[issue](https://github.com/PremBKarki/DFT-Research-AI/issues).

**A wrong number or verdict is the most important kind of report.** Please say which page, the program
and its version, what the app shows and what is right, with a source if possible. A small file that
shows the problem helps. Issues are public: never attach POTCAR files, unpublished data, API keys or
personal data.

**Security problems:** do not write details in a public issue. Use **Security > Report a
vulnerability** in the repository if it is offered, or open an issue that only asks for a private
contact.

## Changes to the code

1. Install as described in the [README](README.md).
2. Add a test. For a formula, compare with an exact or published value and name the source.
3. Run all tests: `.venv\Scripts\python.exe -m pytest`
4. A missing value stays missing. The app never estimates it or shows zero.

By contributing you agree that your work is published under the [MIT licence](LICENSE).
