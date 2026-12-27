# Online demo

The demo shows the app to other people through a web address, free of charge. Your own work stays on
your computer: the demo cannot read your `data` folder or your `.env` file.

| | Your app (`app.py`) | Online demo (`demo/streamlit_app.py`) |
| --- | --- | --- |
| Data | Yours, kept | Public examples, deleted after each visit |
| AI answers | With your Claude key | Always off |
| Who can open it | Only you, on this computer | People with the password |

## Publish it

You need a GitHub account that can manage this repository, and a free Streamlit account.

1. Open <https://share.streamlit.io> and sign in with GitHub. Allow access to your repositories when
   asked.
2. Select **Create app**, then the option for an app that you already have.
3. Fill in:
   - Repository: `PremBKarki/DFT-Research-AI`
   - Branch: `main`
   - Main file path: `demo/streamlit_app.py` (**not** `app.py`: that one has no password)
   - App URL: a free name you like
4. Open **Advanced settings**:
   - Python version: **3.13**
   - Secrets: one line, with a password that you invent, at least 12 characters long:

     ```toml
     demo_password = "write your own long password here"
     ```

   Do not add your Claude key. The demo does not use it.
5. Select **Deploy**. The first start takes several minutes.
6. Recommended: in the app's settings under **Sharing**, choose that only specific people can view the
   app, and enter their e-mail addresses. Then strangers cannot even see the password page.

After each push to `main`, the demo updates itself.

## What visitors can do

They can use all pages with the example files, upload small files (up to 30 MB) and write a trial
manuscript. Good first pages: **Electronic Properties** with `Si_bands`, **Optical Properties** with
`Li6Bi2O7_optics` and **Dynamical Properties** with `Al_phonons`.

The examples are test files of pymatgen and phonopy, **not research results**. Sources and licences:
[demo/examples/SOURCES.md](../demo/examples/SOURCES.md).

## Limits

- Data is deleted when a visitor leaves or reloads the page. The password is then needed again. If the
  internet connection breaks for a moment, trial data can be lost too.
- Uploaded files pass through Streamlit's servers. Do not upload unpublished data or POTCAR files.
- Everyone shares one password. Change it under **Secrets** if it spreads too far.
- "Save for VESTA" writes to the server, so visitors cannot open that file.
- PDF export is not available, because LaTeX is not installed there. The LaTeX files can be downloaded.
- The free server has little memory. Large files can stop the app for all visitors.
- The app sleeps after 12 hours without visitors. Anyone who opens it can wake it up.

## Try it on your computer

Create `.streamlit/secrets.toml` with the `demo_password` line (Git ignores this file), then:

```powershell
.venv\Scripts\python.exe -m streamlit run demo/streamlit_app.py --server.address localhost
```

## If something goes wrong

| Problem | What to do |
| --- | --- |
| "The demo is not set up yet" | The message says what to correct under **Manage app**, **Settings**, **Secrets**. Save, then wait a minute |
| Installation fails | Check that Python 3.13 is selected. To change it, delete the app and deploy it again |
| The app stopped or is very slow | Open **Manage app** and choose **Reboot** |
| Any other error | Read the log under **Manage app** |

To take the demo offline, delete the app at <https://share.streamlit.io>. This does not affect the
repository or your own data.
