# svadba.szathmary.sk

Wedding website built with Astro, deployed to GitHub Pages.

## Invitation QR codes

`invites/` generates one RSVP QR code per invitation from an Excel list (needs [uv](https://docs.astral.sh/uv/)):

```sh
cd invites
cp .env.example .env                                # set your RSVP page address and QR colour
uv run make_invites.py --init guests.xlsx           # create an empty list, then fill it in
uv run --env-file .env make_invites.py guests.xlsx  # write and verify the codes in qr/
```

Keep the list in `invites/`: it holds private names and is git-ignored only there, as is `qr/`.
Columns are described at the top of `make_invites.py`.
