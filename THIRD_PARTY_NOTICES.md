# Third-party notices

## Miyoushe protocol references

The QR login, ZZZ notes and required device-authentication implementation in
`src/zzz_od/miyoushe/client.py` was adapted with reference to these MIT projects:

- [Veersion/dsh-mys-checkin](https://github.com/Veersion/dsh-mys-checkin), `lib/mys.js`: QR login protocol.
- [seriaati/genshin.py](https://github.com/seriaati/genshin.py), ZZZ chronicle component and utility code: notes protocol and request signing.
- [Marchen-orz/MiyoQian](https://github.com/Marchen-orz/MiyoQian), `miyouqian/core/device.py`: required official device authentication.

The application has its own account-scoped storage, validation, cancellation,
UI and tool integration. The notices below apply to the referenced MIT material;
they do not replace the repository's GPL-3.0 license.

MIT License

Copyright (c) 2026 Veersion
Copyright (c) 2021 sadru
Copyright (c) 2026 MiyoQian contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Character reference

The Remiel-Agent character-book notice is preserved separately in
[assets/ai/NOTICE.md](assets/ai/NOTICE.md).

## Public W-Engine image directory

The item ID and image-path mapping in
[assets/game_data/gacha_weapon_images.json](assets/game_data/gacha_weapon_images.json)
comes from the [Enka.Network API data directory](https://github.com/EnkaNetwork/API-docs/blob/master/store/zzz/weapons.json),
retrieved on 2026-12-05. Game artwork belongs to HoYoverse; no game artwork is
included in that JSON file. Images load from Enka.Network as public static assets.
Requests contain no account UID, login credentials or gacha history. Missing
items remain unknown; the directory is not evidence of account ownership.

## pybind11 3.0.1

Remielle Core uses pybind11 headers for its Python bindings.

Copyright (c) 2016 Wenzel Jakob <wenzel.jakob@epfl.ch>, All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
   may be used to endorse or promote products derived from this software
   without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

Please also refer to the file .github/CONTRIBUTING.md, which clarifies licensing of
external contributions to this project including patches, pull requests, etc.
