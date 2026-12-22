# Accessing HAMLET Results with Globus

The **HAMLET Results** Globus collection contains intermediate and final HAMLET
results for PRIDE datasets. The collection is publicly visible and intended for
read-only access. You do not need a Penn State or ROAR account to use these
instructions, but you do need to sign in to Globus.

- [Open HAMLET Results in Globus](https://app.globus.org/file-manager?origin_id=0a1b5bad-418d-407d-9435-05be4359f319&origin_path=%2F)
- Collection UUID: `0a1b5bad-418d-407d-9435-05be4359f319`
- Collection root: `/`

The collection root is the shared HAMLET store; you do not need to enter its
ROAR filesystem path.

## 1. Create an account and sign in

1. Go to [Globus](https://www.globus.org/) and select **Log In**.
2. Choose your university or organization, or use one of the other sign-in
   options such as Google, ORCID, GitHub, or Globus ID. If you prefer a new
   personal Globus ID, select **Globus ID**, then **Sign Up**, and follow the
   registration and verification prompts.
3. Sign in with your chosen identity. If this is your first time using Globus,
   follow the prompts to complete your profile and grant the requested consent.

You can use an existing identity instead of creating a Globus ID. See the
[Globus login tutorial](https://docs.globus.org/guides/tutorials/manage-files/transfer-files/#log_in_with_an_existing_identity)
for screenshots.

## 2. Browse HAMLET Results

1. Open the [HAMLET Results collection](https://app.globus.org/file-manager?origin_id=0a1b5bad-418d-407d-9435-05be4359f319&origin_path=%2F).
2. Sign in if prompted and approve any collection access consent requests.
3. In the Globus File Manager, browse from `/` and open folders by clicking
   them. To return to the collection later, search for **HAMLET Results** or
   the UUID above in the **Collection** field.

Dataset folders are named by PRIDE accession, such as `PXD000070`. Available
files and stages vary by dataset. The store can contain results recovered from
different runs; where present, `stage_recovery_provenance.jsonl` records the
sources of recovered files. See [README.md](README.md) in the collection for
more about its contents.

## 3. Set up a destination on your computer

For transfers to a laptop or desktop, install Globus Connect Personal:

1. On the computer that will receive the files, download
   [Globus Connect Personal](https://app.globus.org/file-manager/gcp).
2. Install and launch it, sign in with the same Globus account, and follow the
   setup prompts to name your personal collection.
3. Choose a destination folder with enough free space and make sure it is
   accessible to Globus Connect Personal and writable by your local account.
   If necessary, add the folder in the application's access settings.
4. Leave Globus Connect Personal running and connected during the transfer.

Globus provides installation instructions for
[Windows](https://docs.globus.org/globus-connect-personal/install/windows/),
[macOS](https://docs.globus.org/globus-connect-personal/install/mac/), and
[Linux](https://docs.globus.org/globus-connect-personal/install/linux/).
Alternatively, you can transfer to another Globus collection where you have
write permission, such as one provided by your institution; ask its
administrator for the collection and destination path.

## 4. Transfer files or folders

1. In the Globus File Manager, open **HAMLET Results** and navigate to the
   files or dataset folder you want.
2. Select **Transfer or Sync to...** to open a second collection panel. Select
   your personal collection, or another writable destination collection, and
   navigate to the destination folder.
3. Select the desired files or folders in the HAMLET panel. Check the source
   and destination, then click the **Start** button pointing toward the
   destination. Transferring copies the data; it does not remove the source.
4. Open **Activity** in the Globus sidebar to check the task. Wait for a
   successful completion status and inspect the task details if there are
   errors. You may need to refresh the destination panel to see the files.

You may close the browser after submitting the transfer, but keep your computer
on, connected to the internet, and running Globus Connect Personal until the
transfer completes. If it disconnects, Globus can resume the transfer when it
reconnects; tasks with no progress for three days may be cancelled.

For a single file, you can also select it and use **Download** if that option
is enabled for this collection. Browser downloads may have size limits and do
not have the retry and integrity-verification features of a Globus transfer.
If **Download** is unavailable, use the transfer steps above.

## Troubleshooting

- **Cannot open the collection or permission denied:** Confirm the UUID and
  that you are signed in, and complete any consent prompts. Public visibility
  does not itself guarantee access; contact the HAMLET collection owner if
  access is denied.
- **Personal collection is offline:** Start Globus Connect Personal on the
  destination computer and verify its internet connection.
- **Destination permission denied or out of space:** Choose a writable folder
  with sufficient free space and check the application's accessible folders.
- **Transfer is delayed or failed:** Open the task in **Activity** and review
  its event log. Reauthenticate if prompted or correct the reported problem.

For further details, see the
[Globus file transfer tutorial](https://docs.globus.org/guides/tutorials/manage-files/transfer-files/)
and [Globus Connect Personal troubleshooting guide](https://docs.globus.org/globus-connect-personal/troubleshooting-guide/).
