<div align="center">

# Google Drive Auto Backup With GUI

## A modern Desktop Appliaction With GUI using Python 3.15

![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![Kali Linux](https://img.shields.io/badge/Kali_Linux-557C94?style=flat&logo=kali-linux&logoColor=white)
[![Linux](https://img.shields.io/badge/Linux-f5ad42?logo=linux&logoColor=black)](https://www.linux.org/)
[![Windows](https://custom-icon-badges.demolab.com/badge/Windows-0078D6?logo=windows11&logoColor=white)](https://www.microsoft.com/en-us/windows)
[![macOS](https://img.shields.io/badge/macOS-000000?logo=apple&logoColor=F0F0F0)](https://www.apple.com/os/macos/)
[![Bash](https://img.shields.io/badge/Bash-4EAA25?logo=gnubash&logoColor=fff)](https://www.gnu.org/software/bash/)
![Google Cloud](https://img.shields.io/badge/Google_Cloud-4285F4?style=flat&logo=google-cloud&logoColor=white)

</div>

---

## Overview

**Google Drive Auto Backup With GUI** is a Python desktop application that monitors a local folder and automatically uploads new or modified files to a folder in Google Drive.

The application keeps local files in place. Google Drive receives a copy, so the backup process does not move or delete the source files.

The application provides a graphical interface for connecting to Google Drive, selecting files, changing the folder being monitored, viewing upload activity, and controlling automatic synchronization. A headless worker mode is also available for running the folder watcher from a terminal without the GUI.

## Features

- **Automatic folder monitoring:** Periodically scans a selected local folder for new or changed files.
- **Automatic uploads:** Uploads eligible files to Google Drive without requiring the user to select each file manually.
- **File stability check:** Waits until a file has remained unchanged for a short period before uploading it.
- **Update existing Drive files:** If a file with the same name already exists in the backup folder, the application updates that file instead of creating another copy.
- **Local files are preserved:** Files are copied to Drive; the application does not delete or move the local source files.
- **Manual file selection:** Choose files through the file picker and copy them into the monitored folder.
- **Drag and drop:** Drop files onto the application window when the optional drag-and-drop dependency is installed.
- **Custom backup location:** Select a different local folder to monitor.
- **Upload progress and activity log:** View connection status, upload progress, activity messages, and the number of files uploaded during the current session.
- **OAuth token reuse:** Saves the authorization token locally and attempts to reuse it on subsequent connections.
- **Headless mode:** Run the watcher from the command line without opening the GUI.
- **Cross-platform design:** Uses Python and platform-specific folder-opening commands for Linux, Windows, and macOS.

## How It Works

The application follows this workflow:

```text
Local Watch Folder
        |
        v
Scan folder periodically
        |
        v
Ignore temporary and hidden files
        |
        v
Check file stability
        |
        v
Check whether file is new or changed
        |
        v
Find matching file in Google Drive
        |
        +---- File exists ----> Update existing Drive file
        |
        +---- File not found -> Upload new Drive file
        |
        v
Write activity log and update progress
```

### Default locations

| Item | Default location / name |
|---|---|
| Local folder to monitor | `~/Backup` |
| Google Drive destination folder | `BackupFolder` |
| OAuth client file | `credentials.json` beside the Python script |
| Saved OAuth token | `token.json` beside the Python script |
| Application settings | `settings.json` beside the Python script |

The local folder can be changed from the GUI or by using the `--dir` command-line option.

## Requirements

- Python 3.15, as specified for this project
- A Google account with Google Drive access
- A Google Cloud project with the Google Drive API enabled
- OAuth 2.0 desktop application credentials
- Internet access when connecting to Google Drive and uploading files


### Python packages

The application uses the following Python packages:

```text
python3 -m pip install --upgrade google-api-python-client google-auth-httplib2 google-auth-oauthlib
 pip install customtkinter tkinterdnd2    
```

`customtkinter` and `tkinterdnd2` are required for the full GUI and optional drag-and-drop functionality. The headless worker does not require the GUI packages.

On Linux, Tkinter may need to be installed using the operating system package manager.

## Installation

### 1. Clone or download the repository

```bash
git clone https://github.com/Melio-1/Google_Drive_Auto_Backup_GUI.git
cd Google_Drive_Auto_Backup_GUI
```

### 2. Create a virtual environment

**Linux / macOS**

```bash
python3 -m venv ~/.venvs/google
```

Activate it:

**Linux / macOS**

```bash
source ~/.venvs/google/bin/activate 
```

**Windows PowerShell**

```powershell
py -m venv "$HOME\.venvs\google"
& "$HOME\.venvs\google\Scripts\Activate.ps1"
```

### 3. Install the dependencies

```bash
python -m pip install --upgrade pip
python -m pip install google-auth google-auth-oauthlib google-api-python-client customtkinter tkinterdnd2
```

On Kali Linux or another Debian-based distribution, if Tkinter is missing:

```bash
sudo apt install python3-tk
```

If your Python installation does not provide a compatible Tkinter package, install the matching Tkinter package for that Python version.

## Google Drive API Setup

The application uses Google OAuth 2.0 to access Google Drive. A Google Cloud OAuth client file is required.

### 1. Create a Google Cloud project

1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Create a new project or select an existing project.
3. Open **APIs & Services → Library**.
4. Search for **Google Drive API**.
5. Enable the Google Drive API for the project.

### 2. Configure OAuth consent

1. Open **Google Auth Platform** or the OAuth consent configuration in Google Cloud Console.
2. Configure the application name and required contact information.
3. Configure the audience and test users as appropriate for your application.
4. Add the required Google Drive scope and complete any applicable verification requirements.

The application requests this Drive scope:

```python
SCOPES = ["https://www.googleapis.com/auth/drive"]
```

This is a broad Drive scope. Review Google's current OAuth policies and consider whether a narrower scope can support the application's required behavior before distributing the application publicly.

### 3. Create OAuth client credentials

1. Open **APIs & Services → Credentials**.
2. Create an OAuth client ID.
3. Choose **Desktop app** as the application type.
4. Download the client JSON file.
5. Rename it to:

```text
credentials.json
```

6. Place it in the same directory as `Drive_Auto_Backup.py`.

The first authorization opens a browser for Google account sign-in and consent. After successful authorization, the application saves a token in `token.json` and attempts to reuse it later.

## Running the Application

### GUI mode

Run the application with its graphical interface:

```bash
python3 Drive_Auto_Backup.py
```

If a saved token exists, the application attempts to connect automatically when it starts.

### Headless worker mode

Run the folder watcher without the GUI:

```bash
python3 Drive_Auto_Backup.py --worker
```

The worker prints activity messages to the terminal. Press `Ctrl+C` to stop it.

### Select a different folder

Specify the folder to monitor:

```bash
python3 Drive_Auto_Backup.py --dir /path/to/your/Backup
```

The selected directory is created if it does not already exist.

## Using the GUI

1. Start the application.
2. Connect to Google Drive using the **Connect to Google Drive** button if it is not already connected.
3. Complete Google authorization in the browser if required.
4. Enable automatic watching using the **auto-upload watching** switch.
5. Place files in the monitored folder, or use **Add files to Backup…** to select files.
6. Watch the Activity panel for upload status and errors.

### GUI controls

| Control | Description |
|---|---|
| Connect to Google Drive / Reconnect | Connects or reconnects to Google Drive |
| Add files to Backup… | Selects files and copies them into the monitored folder |
| Open Backup folder | Opens the currently monitored local folder |
| Change folder… | Selects a different local folder to monitor |
| auto-upload watching | Starts or pauses automatic folder monitoring |
| Activity / clear | Displays activity messages and clears the visible log |
| Progress bar | Shows the current upload progress |
| uploaded this session | Displays the number of files uploaded or updated during the current session |

## Automatic Backup Behavior

The watcher uses periodic directory scanning rather than operating-system file-system event notifications.

The default settings are:

```python
SCAN_INTERVAL = 2.0
STABLE_SECONDS = 2.0
```

- The folder is scanned approximately every two seconds.
- A file must be unchanged for at least the configured stability period before it becomes eligible for upload.
- The watcher observes file size and modification time to identify changes.
- A file is checked across scans before it is uploaded.
- Zero-byte files are skipped by the watcher.
- Failed uploads remain eligible for retry during later scans.

### Files ignored by the watcher

The watcher skips names beginning with:

```text
~$
.
```

It also skips files ending with temporary or partial-download suffixes, including:

```text
.tmp
.part
.crdownload
.partial
.download
.opdownload
```

The watcher scans files in the selected folder; it does not recursively scan subdirectories.

## File Update Behavior

When uploading a file, the application searches the destination Google Drive folder for a file with the same name.

- If a matching file is found, its contents are updated.
- If no matching file is found, a new file is created in the Drive backup folder.

The matching logic uses the file name within the application's destination folder. Files with identical names in different local paths may therefore refer to the same destination file.

## Configuration

The application stores the selected watch directory in `settings.json`.

Example:

```json
{
  "watch_dir": "/path/Backup"
}
```

If no saved directory is available and no `--dir` argument is supplied, the application uses:

```text
~/Backup
```

The settings file is created or updated when the monitored folder is changed through the GUI.

## Project Structure

A typical project directory can look like this:

```text
Drive_Auto_Backup/
├── Drive_Auto_Backup.py
├── README.md
├── LICENSE
├── requirements.txt
├── credentials.json       # private OAuth client credentials
├── token.json             # private user authorization token
└── settings.json          # saved application settings
```

`credentials.json` and `token.json` are generated or obtained during Google OAuth setup. They should not be included in a public repository.

## Security and Privacy

- Keep `credentials.json` and `token.json` private.
- Do not commit OAuth credentials, access tokens, or personal backup files to GitHub.
- Add sensitive files to `.gitignore`.
- Use the minimum Google Drive API scope that supports the intended functionality.
- Review Google OAuth verification and restricted-scope requirements before public distribution.
- The application uploads file contents to Google Drive; use it only for files you intend to store in your Google account.
- The application does not delete local files as part of its backup process.

Example `.gitignore`:

```gitignore
# OAuth secrets and tokens
credentials.json
token.json

# Python
.venv/

# Local backup data
Backup/*
```

## Limitations

- The watcher monitors the selected folder only; it does not recursively monitor subdirectories.
- Automatic monitoring is based on periodic scans, not real-time file-system events.
- Files are matched in Google Drive by name within the destination folder.
- The current Drive scope is broad and may require OAuth review or verification for public distribution.
- Drag-and-drop is optional and requires `tkinterdnd2`.
- The application requires network access for Google Drive operations.
- The application copies selected files into the monitored folder before the watcher uploads them; selecting a folder is not supported by the file picker or drag-and-drop handler.

## Troubleshooting

### `credentials.json` not found

Make sure the OAuth client file is named `credentials.json` and is located beside `Drive_Auto_Backup.py`.

### The browser does not open during connection

If a valid saved token exists, the application may reuse it without opening a browser. If authorization is required, check that the desktop OAuth client configuration is correct and that the environment can launch a browser.

### GUI dependencies are missing

Install the GUI packages:

```bash
python -m pip install customtkinter tkinterdnd2
```

On Debian-based Linux, install Tkinter if needed:

```bash
sudo apt install python3-tk
```

### Files are not uploaded immediately

The watcher waits for files to become stable and checks the folder periodically. Ensure that automatic watching is enabled, the application is connected to Google Drive, and the file is not hidden or temporary.

### Upload failed

Check the Activity panel or terminal output for the error message. Verify internet connectivity, Google account authorization, Drive access, and that the file is available locally.

## License

This project is licensed under the **MIT License**. See the [`LICENSE`](LICENSE.md) file for details.

## Acknowledgments

- [Google Drive API](https://developers.google.com/drive/api)
- [Google API Python Client](https://github.com/googleapis/google-api-python-client)
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter)
- [Python](https://www.python.org/)
