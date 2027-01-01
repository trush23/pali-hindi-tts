# Licenses and credits

Checked on 2026-12-28. This is a reading of the published terms, not legal advice.

The [MIT license](../LICENSE) covers the code, cast files and documents in this repository. The models,
libraries and texts below are not included here and keep their own terms. No model weights are in the repository.

## Voice models

| Model | Used for | License | What it asks |
|---|---|---|---|
| [Indic-Speak](https://huggingface.co/bodhan-ai/indic-speak) (Bodhan AI / AI4Bharat) | pronunciation of the narrator, the Buddha, brahmins | [Indic Open Model License 1.0](https://github.com/Bodhan-AI/bodhan-model-info/tree/main/licenses/indic-open-model-license/v1); built on Llama 3.2 3B ([Llama 3.2 Community License](https://github.com/meta-llama/llama-models/blob/main/models/llama3_2/LICENSE)) | Accept the terms on Hugging Face. See the notes below for audio and for running it as a service. |
| [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts) (AI4Bharat, Hugging Face) | monks' chorus; sound of the Buddha, brahmins, Dhammadinnā | Apache-2.0 | Accept the terms on Hugging Face (the gate text is visible only after login and was not checked). |
| [Maya 2 Native](https://huggingface.co/maya-research/maya2-native) (Maya Research), run with [maya2-mlx](https://github.com/AkashKhamkar/maya2-mlx) | being tried for Hindi; not in any published audio | Apache-2.0 for the weights and both codebases; its audio codec, [Mimi](https://huggingface.co/kyutai/mimi), is CC BY 4.0 | The model card asks to disclose synthetic speech. |
| [SYSPIN VITS, Kannada male](https://huggingface.co/SYSPIN/vits_Kannada_Male) (SPIRE Lab, IISc) | sound of the narrator | MIT; the [SYSPIN corpus](https://aikosh.indiaai.gov.in/home/datasets/details/iisc_syspin_s1_0_corpus.html) is CC BY 4.0 | Credit. |
| [OpenVoice v2](https://huggingface.co/myshell-ai/OpenVoiceV2) (MyShell) | puts one voice's sound on another's pronunciation | MIT | Keep the notice when redistributing the model. |
| [MMS forced aligner](https://pytorch.org/audio/stable/pipelines.html) (Meta, through torchaudio) | checks takes for missing words; makes no audio | CC BY-NC 4.0 | **Non-commercial use only.** |
| [MMS-TTS](https://huggingface.co/facebook/mms-tts-hin) (Meta) | first listening test only, not in any audiobook | CC BY-NC 4.0 | **Non-commercial use only.** |

### Audio made with Indic-Speak

- The license defines synthesized audio as "Output", separately from the model and its derivatives. Its credit,
  share-alike and hosting conditions apply to the model and derivatives, not to Output. So sharing finished audio is allowed.
- Output must not be used for the prohibited purposes in section 10, such as impersonating a real person without consent.
- A model trained substantially on this audio counts as a derivative of Indic-Speak and carries its license. Llama 3.2
  also has a naming rule for models trained on its outputs.
- The model card asks developers to disclose synthetic speech to listeners where appropriate.

### Running it as a service

Letting others call Indic-Speak directly (an API that takes text and returns its audio) needs written approval from
Bodhan AI, unless the host is a registered nonprofit, government or academic body acting for its own purpose, or another
exception in sections 3 and 4 applies. Serving audio files that were made beforehand is not hosting the model.

## Libraries to know about

Installed from `listening_test/requirements*.txt`; not included here.

| Library | License | Used for |
|---|---|---|
| [aksharamukha](https://pypi.org/project/aksharamukha/) | AGPL-3.0 | IAST to Devanagari and Kannada script |
| [uroman](https://github.com/isi-nlp/uroman) | MIT-style, with attribution | Latin spelling of Hindi and Gujarati for the word check |
| [pedalboard](https://pypi.org/project/pedalboard/) | GPL-3.0 | speed, pitch, treble |
| [coqui-tts](https://pypi.org/project/coqui-tts/) | MPL-2.0 | runs SYSPIN and OpenVoice |

MIT code may use these. Anyone who distributes a bundle that includes aksharamukha or pedalboard, or runs a modified
aksharamukha as a network service, should read the GPL and AGPL terms. The audio they help make is not affected.

## Texts

- **Pali root text:** Mahāsaṅgīti edition from SuttaCentral's [bilara-data](https://github.com/suttacentral/bilara-data).
  SuttaCentral states that original texts are in the public domain ([licensing](https://suttacentral.net/licensing)).
- **Translations** in bilara-data are CC0. The Hindi and Gujarati Majjhima translations are by Trushant Majmudar.
  Bhikkhu Sujato's English translation is read only to guess who is speaking (`sutta_audio/survey.py`) and is not included here.
- **SuttaCentral's request on AI:** its licensing page asks that its content not be used to create datasets for generative
  AI, and the translations' license statement asks that they not be used in AI training or "AI-derived technologies". These
  are requests, not license conditions. This project does not train any model on the texts.

## Suggested credit for the audio

> Synthetic speech, not a human recording. Pali text: Mahāsaṅgīti edition, SuttaCentral. Voices: built with Indic-Speak from
> Bodhan AI / AI4Bharat; Indic Parler-TTS (AI4Bharat and Hugging Face); SYSPIN (SPIRE Lab, IISc Bengaluru); OpenVoice v2 (MyShell).
> Made with pali-hindi-tts by Trushant Majmudar.

Name only the voices a given recording uses (its cast file lists them).
