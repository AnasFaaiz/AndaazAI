# Project: AndaazAI (Andaaz Se — AWS Winter Hack)

## 1. Problem Statement & Core Goal
Turn a pre-recorded cooking video with informal, code-switched Hindi/Hinglish narration (e.g., Dadi making *gajar ka halwa*) into a beginner-proof, reproducible recipe.

**The Hard Part:** Lining up what the cook *says* with what they *do*—specifically resolving vague verbal cues ("thoda sa", "andaaz se", "jab tak rang badle") using visual evidence from the video, and preserving visual checkpoints (e.g., how the carrots should look before milk goes in).

---

## 2. Architecture Philosophy (Audio-First, Vision-Triggered)
We treat this as a **batch multimodal ETL pipeline**, NOT a real-time video analytics app.

### Strict Non-Goals (DO NOT BUILD)
- NO live WebSocket streaming or real-time ASR.
- NO continuous frame-by-frame computer vision (no YOLO, OpenCV hand tracking, or action recognition models).
- NO separate translation API (e.g., Amazon Translate)—LLMs handle noisy Hinglish repair and translation natively.

---

## 3. AWS & Tech Stack
- **Storage:** Amazon S3 (raw uploaded video, extracted filmstrips, checkpoint frames, final JSON).
- **Batch ASR:** Amazon Transcribe (`hi-IN` or multi-language `hi-IN` + `en-IN`) for word-level timestamps.
- **Agent Orchestration:** AWS Strands Agents (Python).
- **LLM & Vision:** Amazon Bedrock (Amazon Nova Pro by default; any multimodal Claude model enabled in the chosen region also works) for Hinglish cleanup, ambiguity detection, and multimodal filmstrip inspection. The model ID must match the region: `us.*` inference profiles only work from US regions, so with S3/Transcribe in `ap-south-1` this project uses the `apac.amazon.nova-pro-v1:0` profile (decided; Bedrock invocation is still unverified pending account verification).
- **Media Processing:** FFmpeg (local/Lambda) for targeted frame extraction and contact-sheet stitching.

---

## 4. End-to-End Pipeline Flow
1. **Ingest:** User uploads a single pre-recorded cooking video (`video.mp4`) to S3 along with the dish name (e.g., `Gajar ka Halwa`).
2. **Transcribe:** Run batch Amazon Transcribe job → retrieve timestamped transcript segments. (Word-level `items` are available for tight clip boundaries; the scaffold currently uses sentence-level `audio_segments`.)
3. **Ambiguity Detection (Strands Agent):**
   - Agent reads the full noisy transcript and repairs cooking domain terms.
   - Identifies **5–10 underspecified timestamps**: vague quantities ("thoda sa", "andaaz se"), deictic references ("ab ye daal do"), and visual state cues ("rang badal jaye", "ghee chhod de").
4. **Targeted Vision Tool (`inspect_moment`):**
   - For each flagged timestamp `t`, FFmpeg extracts **5 frames across `[t - 3s, t + 5s]`** (solving speech-action lead/lag) and stitches them into a single labeled horizontal filmstrip image.
   - Sends the filmstrip + exact quote to Bedrock Vision.
   - **Utensil Anchoring:** Model first identifies the vessel/gesture (e.g., *"half a steel katori"*, *"1 serving ladle"*), then converts to beginner units (*"~100g"*, *"~2 tbsp"*).
   - **Honest Uncertainty:** If steam or camera angle blocks the action, return `"confidence": "low"` instead of hallucinating.
5. **Synthesis & Diff:**
   - Generates structured recipe with quantified ingredients, **Before → Ready** visual checkpoint frames, micro-clip timestamps (`start_sec`, `end_sec`), and a **"Dadi's Twist"** section comparing this version against a canonical baseline of the dish.

---

## 5. Target Output Schema (`recipe.json`)
```json
{
  "dish_name": "Gajar ka Halwa",
  "dadis_twists": [
    "Adds khoya at the end instead of reducing milk for 45 minutes",
    "Roasts crushed cardamom directly in ghee before adding carrots"
  ],
  "ingredients": [
    {
      "item": "Ghee",
      "spoken_cue": "thoda sa ghee",
      "visual_anchor": "1 small metal serving spoon",
      "estimated_quantity": "~2 tbsp",
      "confidence": "high",
      "clip_timestamp": { "start_sec": 12, "end_sec": 18 }
    }
  ],
  "steps": [
    {
      "step_number": 2,
      "instruction": "Sauté the grated carrots on medium heat until moisture evaporates and color deepens.",
      "spoken_quote": "Jab tak rang badal jaye aur paani sukh jaye",
      "visual_checkpoint": {
        "before_frame_url": "s3://.../step2_before.jpg",
        "ready_frame_url": "s3://.../step2_ready.jpg",
        "what_to_look_for": "Carrots shrink in volume, turn deep orange-red, no liquid pooling at the base."
      },
      "confidence": "high",
      "clip_timestamp": { "start_sec": 65, "end_sec": 74 }
    }
  ]
}
```

Frame URLs in `visual_checkpoint` are attached by code after synthesis (the LLM supplies step times only), and `end_sec` must be `>= start_sec`.

---

## 6. Status & Open Decisions

**Status:** the pipeline is implemented under `src/andaazai/` (see `AGENTS.md` for the repo map, commands, conventions and known issues) and covered by offline tests with fake AWS clients, plus a `--dry-run` mode that runs end to end with no AWS calls. S3 and Transcribe access work on the account; **Bedrock invocation is blocked pending an AWS support case**, so the vision/LLM path has never run against a real model and the Transcribe parser has never seen real output.

**Pipeline shape (implemented):**
1. Structured LLM call → `list[AmbiguousMoment]` (1–10, validated, clamped to the video length).
2. Deterministic loop over flagged moments → `inspect_moment` → `MomentInspectionResult` (failures degrade to `confidence="low"`; if every inspection fails the run stops).
3. Synthesis call → `RecipeDraft` (no URLs), then code extracts the Before/Ready frames and builds the final `Recipe` with real URIs.

**Decided:** Bedrock model `apac.amazon.nova-pro-v1:0` in `ap-south-1`; filmstrip default is a single row of 240px-tall frames (~2100px wide), with a grid layout available via settings.

**Open decisions:**
- Whether the single-row filmstrip is readable enough for the model (needs a real Bedrock run).
- How end users open frames: presigned URLs vs a public frames prefix (`s3://` links are not browser-viewable).
- Golden `recipe.json` for the Dadi demo video to use as the eval baseline.

**AWS setup (no secrets here):** a named CLI profile `andaazai` (select it with `export AWS_PROFILE=andaazai`), region `ap-south-1`, a private S3 bucket whose name is in the gitignored `.env`. IAM, S3 and Transcribe listing work. Bedrock `Converse` returns `ValidationException: Operation not allowed` for every Nova model in `ap-south-1` and `us-east-1`, and Service Quotas shows cross-region inference quotas at 0 (not adjustable by the user). An AWS support case is open; the account's plan type (free vs paid) is unconfirmed.

## 7. Resume Here (next steps, in order)

1. **Check the AWS support case** for the Bedrock block, and ask the hackathon organizers to escalate. Retest with one small `aws bedrock-runtime converse` call (see the known-issues note in `AGENTS.md`).
2. **Run the real Transcribe test.** Needs a 10–30s Hindi/Hinglish clip at `samples/clip.*` (gitignored). Upload it to `jobs/transcribe-test/raw/`, run one job with `hi-IN` + `en-IN`, then replace `tests/fixtures/transcribe_sample.json` with the real output and fix `parse_transcript` if the shape differs. Costs well under a cent.
3. **When Bedrock works:** run `andaazai process <video> --dish "Gajar ka Halwa"` on a short real video, inspect the filmstrips and `recipe.json` under `.andaazai_work/<job_id>/`, then tune the prompts in `agents/prompts.py` and the filmstrip layout.
4. **Later, if time allows:** presigned URLs for frame links, a golden `recipe.json` for evaluation, and a fallback vision provider if Bedrock stays blocked.

Until Bedrock is unblocked, `andaazai process VIDEO --dish ... --dry-run` demos the full flow with clearly labeled canned output.
