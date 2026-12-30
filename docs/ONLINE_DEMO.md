# Online demo

**Address to share: <https://dft-research-ai.vercel.app>**

The demo shows the app to other people through a web address, free of charge. Your own work stays on
your computer: the demo cannot read your `data` folder or your `.env` file.

| | Your app (`app.py`) | Online demo (`demo/streamlit_app.py`) |
| --- | --- | --- |
| Data | Yours, kept | Public examples, deleted after each visit |
| AI answers | With your Claude key | Always off |
| Who can open it | Only you, on this computer | Everyone |

## Publish it

You need a GitHub account that can manage this repository, and a free Streamlit account.

1. Open <https://share.streamlit.io> and sign in with GitHub. Allow access to your repositories when
   asked.
2. Select **Create app**, then the option for an app that you already have.
3. Fill in:
   - Repository: `PremBKarki/DFT-Research-AI`
   - Branch: `main`
   - Main file path: `demo/streamlit_app.py` (**not** `app.py`: there, all visitors would share the same data)
   - App URL: a free name you like
4. Open **Advanced settings** and choose Python version **3.13**. Leave **Secrets** empty: the demo needs
   no password and no key.
5. Select **Deploy**. The first start takes several minutes.

Everyone who knows the address can open the demo. To limit it, open the app's settings, then
**Sharing**, and allow only specific people.

After each push to `main`, Streamlit downloads the new code, and the demo uses it when a page is opened or
reloaded. If a page still behaves as before, choose **Reboot app** under **Manage app**, then **Reboot**
again in the window that asks for confirmation.

## The Vercel address

The app runs on Streamlit at <https://dft-research-ai.streamlit.app>. The Vercel address is one small
page, `demo/vercel/index.html`, that shows the Streamlit app inside it. So:

- Updates of the app appear at both addresses. Do not delete the app on Streamlit.
- If the app sleeps or a browser blocks the inner page, visitors use the link **Open the app directly**.
- A push to GitHub does **not** update the Vercel page itself. This is needed only if the Streamlit
  address changes: correct both addresses in `index.html`, then publish the folder `demo/vercel` again in
  the Vercel project `dft-research-ai`.

## What visitors can do

They can use all pages with the example files, upload small files (up to 30 MB) and write a trial
manuscript. Good first pages: **Electronic Properties** with `Si_bands`, **Optical Properties** with
`Li6Bi2O7_optics` and **Dynamical Properties** with `Al_phonons`.

The examples are test files of pymatgen and phonopy, **not research results**. Sources and licences:
[demo/examples/SOURCES.md](../demo/examples/SOURCES.md).

## Limits

- Data is deleted when a visitor leaves or reloads the page. If the
  internet connection breaks for a moment, trial data can be lost too.
- Uploaded files pass through Streamlit's servers. Do not upload unpublished data or POTCAR files.
- "Save for VESTA" writes to the server, so visitors cannot open that file.
- PDF export is not available, because LaTeX is not installed there. The LaTeX files can be downloaded.
- The free server has little memory. Large files can stop the app for all visitors.
- The app sleeps after 12 hours without visitors. Anyone who opens it can wake it up.

## Try it on your computer

```powershell
.venv\Scripts\python.exe -m streamlit run demo/streamlit_app.py --server.address localhost
```

## If something goes wrong

| Problem | What to do |
| --- | --- |
| The page still shows an old version | Open **Manage app**, choose **Reboot app** and confirm |
| Installation fails | Check that Python 3.13 is selected. To change it, delete the app and deploy it again |
| The app stopped or is very slow | Open **Manage app**, choose **Reboot app** and confirm |
| Any other error | Read the log under **Manage app** |

To take the demo offline, delete the app at <https://share.streamlit.io> and the project
`dft-research-ai` at <https://vercel.com>. This does not affect the
repository or your own data.
