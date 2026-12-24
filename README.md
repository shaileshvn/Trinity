# Trinity

A voice assistant for this PC. Speak or type in Hindi, Hinglish or English. She answers
out loud, runs the PC, and types exactly what you say.

## Start

Double-click **`Start Trinity.cmd`**. Her window opens and asks for a key:

| Key | Needed? | What it is for |
|---|---|---|
| An AI key, [Google Gemini](https://aistudio.google.com/apikey) to begin with | Yes | Her brain: talking, planning, running the PC |
| An audio service, any from the list below | No, but better | Hearing Hindi more exactly and sooner, a different voice, or both |

A key is checked before it is saved, works at once, and stays in
`C:\Users\<you>\.trinity\cloud-keys.env`, outside this folder. Change it any time in her
window: **Settings, Brain and voice keys**.

## What to say

| | Hindi / Hinglish | English |
|---|---|---|
| Wake her | "ट्रिनिटी, ..." | "Trinity, ..." |
| Apps and sites | "क्रोम खोलो", "youtube kholo" | "open Chrome" |
| Sound | "आवाज़ बढ़ाओ", "volume 40 karo" | "volume 40" |
| Music | "गाना रोको", "अगला गाना" | "pause", "next song" |
| Time and date | "समय क्या हुआ", "आज क्या तारीख है" | "what time is it" |
| Reminders | "मुझे 7 बजे याद दिलाना..." | "remind me at 7 to..." |
| Any task on the PC | "यूट्यूब पर अरिजीत का गाना चला दो" | "play an Arijit song on YouTube" |
| WhatsApp | "राहुल को व्हाट्सएप करो कि मैं लेट हूँ" (she reads it back; say "हाँ" to send, "नहीं" to remove it) | "WhatsApp Rahul that I'm running late" |
| Make a folder | "डेस्कटॉप पर Bills नाम का फोल्डर बनाओ" | "Make a folder called Bills on the desktop" |
| Move or copy files | "Downloads की सारी फाइलें Old फोल्डर में डाल दो" | "Move the two PDF files in Downloads into Bills" |
| Find, list | "Bills फोल्डर में क्या है" | "Find my file called invoice" |
| Delete (to the Recycle Bin) | "Bills फोल्डर से notes फाइल डिलीट कर दो" | "Delete the file notes from the Bills folder" |
| Stop her | "रुको", "बस", "चुप" | "stop" |

## Choose an audio service

In **Settings, Brain and voice keys**, pick one to listen with and one to speak with. They
can be different, and each is optional: without one, this PC listens and a free voice speaks.

| Service | Listens | Speaks Hindi |
|---|:---:|:---:|
| [Fish Audio](https://fish.audio/app/api-keys) | yes | yes |
| [Sarvam AI](https://dashboard.sarvam.ai) (made for Indian languages) | yes | yes |
| [ElevenLabs](https://elevenlabs.io/app/settings/api-keys) | yes | yes |
| NVIDIA (free, the same key as for her brain) | English only; this PC hears the Hindi | no |
| [Deepgram](https://console.deepgram.com), [Groq](https://console.groq.com/keys), [OpenAI](https://platform.openai.com/api-keys) | yes | no |
| Any other with an OpenAI-style address | yes | depends on it |

To use one particular voice, paste its voice ID. If a service fails or runs out of credit,
she goes back to this PC and the free voice by herself.

## How she hears

She hears in two ways. In the background (the orb), speech is recognised on this PC and
never leaves it, unless you pick an audio service to listen with: then what you say after
her name goes there. In her window, with **Hands-free** on (it is from the start), the browser recognises it: faster
and better at Hindi, but the audio goes to Microsoft or Google. Settings in the window
can switch that to private.

## Running the PC

Ask for the whole task in one sentence. She looks at the screen, clicks, types and scrolls,
checks the result, and goes on for up to 25 screens. She reads the names of buttons, and
with Gemini, OpenAI or Claude she also sees a picture of the window, so she finds icons and
pictures that have no name. If something is unclear she asks, and your answer continues the
same task.

Stop her by pressing **Esc twice** or moving the mouse. Anything that sends, deletes or
buys waits for a clear "हाँ" / "yes", and so does every command typed into a terminal. She never
types passwords. A picture of a window goes to an AI that can see while she works in it, and when
you ask "what is on my screen", but never while a password box or a key she recognises is showing.

## Exact typing

- **One line:** "टाइप करो मैं कल आऊँगा" types just *मैं कल आऊँगा*.
- **Typing mode:** say "टाइपिंग मोड चालू करो", click where the text should go, and talk.
  Every sentence is typed as it was heard; the AI never sees or changes it.
  - "नई लाइन" starts a new line, "ये हटाओ" undoes the last sentence.
  - "टाइपिंग बंद करो" ends it. It also ends after 5 quiet minutes.
- She never types into password fields.

## Settings worth knowing

Add these to `cloud-keys.env`, then restart Trinity:

| Setting | Default | What it does |
|---|---|---|
| `TRINITY_DESKTOP_STT` | (empty) | One Whisper model for everything, e.g. `medium`: hears better, much slower. Empty uses a Hindi model for Hindi and an English one for English. |
| `TRINITY_STT_LANGUAGE` | `auto` | `hi` or `en` to fix one language. |
| `TRINITY_HINDI_VOICE` | `hi-IN-SwaraNeural` | `hi-IN-MadhurNeural` is the male voice. |
| `TRINITY_VOICE` | `en-IN-NeerjaNeural` | The voice for English. |
| `TRINITY_PILOT_EYES` | (empty) | `0`: never send pictures of windows. |
| `TRINITY_HEAR_MODEL`, `TRINITY_SPEAK_MODEL` | (empty) | Another model of your audio service. Fish Audio speaks with its free `s3-pro-free`; `s3-pro` is the paid one. |
| `TRINITY_FX` | `0.2` | Metallic effect: 0 is a clean voice. |

## Install on another PC

Needs [uv](https://docs.astral.sh/uv/) and Node.js 22.22 or newer. In this folder:

```powershell
uv sync --python 3.13 --extra desktop --extra trinity-desktop --extra browser
cd frontend; npx -y npm@11.19.0 install
```

## Licence

Apache 2.0, see `LICENSE`. Keep `LICENSE` and `NOTICE` with any copy you share.
