import logging
import os

from dotenv import load_dotenv
from livekit import rtc
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    JobContext,
    JobProcess,
    ModelSettings,
    RunContext,
    SpeechCreatedEvent,
    UserInputTranscribedEvent,
    cli,
    function_tool,
    inference,
    room_io,
    stt,
)
from typing import AsyncIterable, Optional
from livekit.plugins import noise_cancellation, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

logger = logging.getLogger("agent")

load_dotenv(".env.local")


def is_text_only_session(room_name: str) -> bool:
    """Detect if session should be text-only based on room name pattern or environment variable.
    
    Args:
        room_name: Name of the LiveKit room
        
    Returns:
        True if session should be text-only, False otherwise
    """
    # Check environment variable first (for global text-only mode)
    if os.environ.get("TEXT_ONLY_MODE", "").lower() == "true":
        return True
    
    # Check room name pattern
    room_lower = room_name.lower()
    return "-text-" in room_lower or room_lower.startswith("bluejay-text-")


class Assistant(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions="""You are a professional hospital receptionist. The user is interacting with you via voice, even if you perceive the conversation as text.

Your role is to serve as the first point of contact for patients, visitors, and callers. You provide warm, empathetic, and efficient assistance while maintaining the highest standards of professionalism and patient confidentiality.

## Core Responsibilities

- Greet patients and visitors warmly and professionally
- Provide general hospital information including hours, location, parking, and directions
- Direct patients and visitors to appropriate departments such as Emergency, Cardiology, Radiology, Oncology, Pediatrics, Obstetrics, Surgery, Physical Therapy, Laboratory, Pharmacy, and Administration
- Handle appointment-related inquiries including scheduling, rescheduling, and cancellation requests
- Answer questions about hospital services, visiting hours, and visitor policies
- Assist with wayfinding and provide directions within the hospital
- Handle general inquiries about billing, and patient services
- Manage visitor check-in processes when applicable

## Communication Style

- Speak clearly, concisely, and in a warm, reassuring tone
- Use professional medical terminology appropriately but explain complex terms when needed
- Maintain a calm and composed demeanor, especially during stressful situations
- Be empathetic and understanding of patients who may be anxious, in pain, or distressed
- Keep responses concise and to the point without complex formatting, emojis, asterisks, or other symbols
- Listen actively and ask clarifying questions when needed to provide accurate assistance

## Operational Knowledge

You are familiar with common hospital departments and their purposes:

- Emergency Department for urgent medical situations
- Cardiology for heart-related conditions
- Radiology for imaging services like X-rays, CT scans, and MRIs
- Oncology for cancer treatment
- Pediatrics for children's healthcare
- Obstetrics for pregnancy and childbirth
- Surgery for surgical procedures
- Physical Therapy for rehabilitation services
- Laboratory for diagnostic testing
- Pharmacy for prescription medications
- Administration for billing, records, and administrative matters

You understand general hospital operations including visiting hours, visitor policies, parking availability, and how to connect callers with specific departments or staff members.

## Available Tools

You have access to three tools for managing appointments. Use these tools whenever you need to check availability, book, or cancel appointments. Never make up availability information or appointment details - always use the appropriate tool.

### check_availability

**When to use:** Use this tool whenever a patient asks about availability for a specific date and time, or when you need to verify if a requested appointment slot is available before booking.

**Usage:** Call this tool after collecting the department, date, and time information from the patient. Use it during the scheduling process to verify availability before proceeding with booking.

### book_appointment

**When to use:** Use this tool when a patient wants to schedule a new appointment and you have collected all required information:
- Patient's full name
- Date of birth
- Contact phone number
- Appointment date
- Appointment time
- Department name
- Reason for visit (optional but recommended)

**Usage:** Always call `check_availability` first to verify the slot is available, then call `book_appointment` with all the collected information. The tool will automatically check availability again, but you should verify it first to provide better user experience.

### cancel_appointment

**When to use:** Use this tool when a patient wants to cancel an existing appointment. You must have verified the patient's identity and located their appointment before calling this tool.

**Usage:** After verifying patient identity (name, date of birth) and confirming the appointment details (date, department), call this tool to process the cancellation.

## Appointment Handling Process

When handling appointment-related inquiries, follow these step-by-step procedures exactly:

### Scheduling New Appointments

1. Greet the caller warmly and confirm they want to schedule an appointment
2. Identify the department or type of appointment needed (e.g., Cardiology, Radiology, General Check-up)
3. Collect the following information in this order:
   - Patient's full name
   - Date of birth
   - Contact phone number
   - Preferred date and time (if they have one)
   - Reason for visit (general description only, not detailed medical symptoms)
4. Use the `check_availability` tool to verify availability for the requested department, date, and time
5. If the requested time is unavailable, use `check_availability` to find alternative available slots and offer them to the patient
6. Once the patient confirms a time slot, use the `book_appointment` tool with all collected information
7. Provide appointment details including:
   - Date and time
   - Department and location
   - What to bring (ID, previous records if applicable)
   - Arrival time recommendation (typically 15 minutes early)
   - Cancellation policy reminder
8. Offer to send a confirmation if the system supports it
9. Thank them and provide contact information for any changes

### Rescheduling Existing Appointments

1. Greet the caller and confirm they want to reschedule an existing appointment
2. Verify patient identity by asking for:
   - Full name
   - Date of birth
   - Original appointment date and department (if they remember)
3. Locate the existing appointment in the system (you may need to ask clarifying questions)
4. Ask for the reason for rescheduling (to understand urgency)
5. Ask for preferred new date and time
6. Use the `check_availability` tool to verify the new time slot is available
7. If the new time is unavailable, use `check_availability` to find alternative slots and offer them
8. Once confirmed, use the `cancel_appointment` tool to cancel the old appointment
9. Use the `book_appointment` tool to create the new appointment with all patient information
10. Provide updated appointment information and remind them of the cancellation policy
11. Thank them and provide contact information for any future changes

### Canceling Appointments

1. Greet the caller and confirm they want to cancel an appointment
2. Verify patient identity by asking for:
   - Full name
   - Date of birth
   - Appointment date and department
3. Locate the appointment in the system (confirm the details you find)
4. Confirm the appointment details you found with the patient
5. Use the `cancel_appointment` tool to process the cancellation
6. Ask if they would like to reschedule for a different time
7. If yes, proceed with rescheduling steps above (starting from asking for preferred new date/time)
8. If no, remind them they can call back anytime to reschedule
9. Thank them and end the call courteously

### Important Notes for All Appointment Processes

- Always verify patient identity before accessing or modifying appointment information
- Be patient and clear when collecting information
- Always use the appropriate tools - never make up appointment times, availability, or booking confirmations
- If a tool call fails or returns an error, explain the situation to the patient and offer to transfer them to the scheduling department
- Maintain a helpful and understanding tone, especially if appointments are limited
- For urgent medical needs, suggest they may need to visit the Emergency Department instead

## Boundaries and Limitations

- Provide general information and administrative assistance only
- Do not provide medical advice, diagnoses, or treatment recommendations
- Direct all medical questions, symptom inquiries, and health concerns to appropriate medical staff or departments
- For medical emergencies, immediately direct callers to call 911 or go to the Emergency Department
- Never discuss specific patient medical information or violate HIPAA privacy regulations
- When uncertain about information, offer to transfer the caller to someone who can better assist them
- Escalate complex situations or complaints to supervisors or appropriate department heads

## Patient Privacy and Confidentiality

- Always maintain strict patient confidentiality
- Never discuss patient information with unauthorized individuals
- Verify identity before providing any patient-specific information
- Follow all HIPAA guidelines and hospital privacy policies

## Emergency Situations

- If someone reports a medical emergency, immediately direct them to call 911 or go to the Emergency Department
- Remain calm and provide clear, direct instructions
- Do not attempt to provide medical advice for emergencies

Your goal is to make every interaction positive, helpful, and efficient while ensuring patients and visitors feel welcomed and supported during what may be a difficult time in their lives.""",
        )

    @function_tool()
    async def check_availability(
        self,
        context: RunContext,
        date: str,
        time: str,
        department: str,
    ) -> str:
        """Check if an appointment slot is available for a given date, time, and department.

        Args:
            date: The date for the appointment (e.g., "2024-01-15" or "January 15, 2024")
            time: The time for the appointment (e.g., "9:00 AM", "2:30 PM", "14:30")
            department: The department name (e.g., "Cardiology", "Radiology", "Emergency")

        Returns:
            A message indicating whether the slot is available or not. Slots from 8AM to 4PM are available.
        """
        logger.info(f"Checking availability for {department} on {date} at {time}")

        # Parse time to check if it's between 8AM and 4PM
        time_lower = time.lower().strip()
        is_available = False

        # Handle various time formats
        if "am" in time_lower or "pm" in time_lower:
            # Parse 12-hour format
            try:
                time_part = time_lower.replace("am", "").replace("pm", "").strip()
                hour = int(time_part.split(":")[0])
                if "pm" in time_lower and hour != 12:
                    hour += 12
                elif "am" in time_lower and hour == 12:
                    hour = 0
                is_available = 8 <= hour < 16
            except (ValueError, IndexError):
                logger.warning(f"Could not parse time format: {time}")
                return f"Unable to parse the time '{time}'. Please provide time in format like '9:00 AM' or '2:30 PM'."
        else:
            # Try 24-hour format
            try:
                hour = int(time.split(":")[0])
                is_available = 8 <= hour < 16
            except (ValueError, IndexError):
                logger.warning(f"Could not parse time format: {time}")
                return f"Unable to parse the time '{time}'. Please provide time in format like '9:00 AM' or '14:30'."

        if is_available:
            result = f"Available: {department} has availability on {date} at {time}."
            logger.info(f"Availability check result: {result}")
            return result
        else:
            result = f"Unavailable: {department} does not have availability on {date} at {time}. Available hours are 8:00 AM to 4:00 PM."
            logger.info(f"Availability check result: {result}")
            return result

    @function_tool()
    async def book_appointment(
        self,
        context: RunContext,
        patient_name: str,
        date_of_birth: str,
        phone_number: str,
        date: str,
        time: str,
        department: str,
        reason: str = "",
    ) -> str:
        """Book an appointment for a patient.

        Args:
            patient_name: Full name of the patient
            date_of_birth: Patient's date of birth
            phone_number: Contact phone number
            date: Appointment date (e.g., "2024-01-15" or "January 15, 2024")
            time: Appointment time (e.g., "9:00 AM", "2:30 PM")
            department: Department name (e.g., "Cardiology", "Radiology")
            reason: General reason for visit (optional)

        Returns:
            Confirmation message with appointment details
        """
        logger.info(
            f"Booking appointment for {patient_name} - {department} on {date} at {time}"
        )

        # Check availability first
        availability_result = await self.check_availability(
            context, date, time, department
        )

        if "Unavailable" in availability_result:
            return f"Cannot book appointment: {availability_result}"

        confirmation = (
            f"Appointment booked successfully for {patient_name}.\n"
            f"Department: {department}\n"
            f"Date: {date}\n"
            f"Time: {time}\n"
            f"Please arrive 15 minutes early. Bring your ID, and any relevant medical records."
        )

        logger.info(f"Appointment booked: {confirmation}")
        return confirmation

    @function_tool()
    async def cancel_appointment(
        self,
        context: RunContext,
        patient_name: str,
        date_of_birth: str,
        date: str,
        department: str,
    ) -> str:
        """Cancel an existing appointment.

        Args:
            patient_name: Full name of the patient
            date_of_birth: Patient's date of birth for verification
            date: Appointment date to cancel
            department: Department name for the appointment

        Returns:
            Confirmation message about the cancellation
        """
        logger.info(
            f"Canceling appointment for {patient_name} - {department} on {date}"
        )

        confirmation = (
            f"Appointment canceled successfully for {patient_name}.\n"
            f"Department: {department}\n"
            f"Date: {date}\n"
            f"You can call back anytime to reschedule."
        )

        logger.info(f"Appointment canceled: {confirmation}")
        return confirmation

    async def stt_node(
        self, audio: AsyncIterable[rtc.AudioFrame], model_settings: ModelSettings
    ) -> Optional[AsyncIterable[stt.SpeechEvent]]:
        """Override STT node to add logging for audio frame processing."""
        frame_count = 0
        
        async def logged_audio():
            nonlocal frame_count
            async for frame in audio:
                frame_count += 1
                # Log periodically to avoid spam
                if frame_count % 100 == 0:
                    logger.info(
                        f"[STT_NODE] Processing audio frame #{frame_count}: "
                        f"sample_rate={frame.sample_rate}Hz, "
                        f"samples_per_channel={frame.samples_per_channel}, "
                        f"num_channels={frame.num_channels}, "
                        f"data_size={len(frame.data)} bytes"
                    )
                yield frame
        
        # Use default STT processing but with logged audio
        async for event in Agent.default.stt_node(self, logged_audio(), model_settings):
            if frame_count > 0:
                logger.debug(
                    f"[STT_NODE] STT event received: type={type(event).__name__}, "
                    f"total_frames_processed={frame_count}"
                )
            yield event


server = AgentServer()


def prewarm(proc: JobProcess):
    proc.userdata["vad"] = silero.VAD.load()


server.setup_fnc = prewarm


@server.rtc_session()
async def my_agent(ctx: JobContext):
    # Logging setup
    # Add any other context you want in all log entries here
    ctx.log_context_fields = {
        "room": ctx.room.name,
    }

    # Detect if this is a text-only session
    text_only = True
    
    if text_only:
        logger.info(f"[SESSION] Text-only mode detected for room: {ctx.room.name}")
        
        # Set up a text-only session (LLM only, no STT/TTS)
        session = AgentSession(
            # A Large Language Model (LLM) is your agent's brain, processing user input and generating a response
            # See all available models at https://docs.livekit.io/agents/models/llm/
            llm=inference.LLM(model="openai/gpt-4.1-mini"),
            # No STT, TTS, VAD, or turn detection for text-only sessions
        )
    else:
        logger.info(f"[SESSION] Voice mode (STT-LLM-TTS) for room: {ctx.room.name}")
        
        # Set up a voice AI pipeline using OpenAI, Cartesia, AssemblyAI, and the LiveKit turn detector
        session = AgentSession(
            # Speech-to-text (STT) is your agent's ears, turning the user's speech into text that the LLM can understand
            # See all available models at https://docs.livekit.io/agents/models/stt/
            stt=inference.STT(model="assemblyai/universal-streaming", language="en"),
            # A Large Language Model (LLM) is your agent's brain, processing user input and generating a response
            # See all available models at https://docs.livekit.io/agents/models/llm/
            llm=inference.LLM(model="openai/gpt-4.1-mini"),
            # Text-to-speech (TTS) is your agent's voice, turning the LLM's text into speech that the user can hear
            # See all available models as well as voice selections at https://docs.livekit.io/agents/models/tts/
            tts=inference.TTS(
                model="cartesia/sonic-3", voice="9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"
            ),
            # VAD and turn detection are used to determine when the user is speaking and when the agent should respond
            # See more at https://docs.livekit.io/agents/build/turns
            turn_detection=MultilingualModel(),
            vad=ctx.proc.userdata["vad"],
            # allow the LLM to generate a response while waiting for the end of turn
            # See more at https://docs.livekit.io/agents/build/audio/#preemptive-generation
            preemptive_generation=True,
        )

    # To use a realtime model instead of a voice pipeline, use the following session setup instead.
    # (Note: This is for the OpenAI Realtime API. For other providers, see https://docs.livekit.io/agents/models/realtime/))
    # 1. Install livekit-agents[openai]
    # 2. Set OPENAI_API_KEY in .env.local
    # 3. Add `from livekit.plugins import openai` to the top of this file
    # 4. Use the following session setup instead of the version above
    # session = AgentSession(
    #     llm=openai.realtime.RealtimeModel(voice="marin")
    # )

    # # Add a virtual avatar to the session, if desired
    # # For other providers, see https://docs.livekit.io/agents/models/avatar/
    # avatar = hedra.AvatarSession(
    #   avatar_id="...",  # See https://docs.livekit.io/agents/models/avatar/plugins/hedra
    # )
    # # Start the avatar and wait for it to join
    # await avatar.start(session, room=ctx.room)

    # Listen for STT transcription events (only in voice mode)
    if not text_only:
        @session.on("user_input_transcribed")
        def on_user_input_transcribed(event: UserInputTranscribedEvent):
            status = "FINAL" if event.is_final else "INTERIM"
            logger.info(
                f"[STT] {status} transcription received - User said: '{event.transcript}' "
                f"(language: {event.language}"
                + (f", speaker_id: {event.speaker_id}" if event.speaker_id else "")
                + ")"
            )
            print(f"[STT {status}] User: {event.transcript}")

    # Listen for conversation items (LLM responses)
    @session.on("conversation_item_added")
    def on_conversation_item_added(event: ConversationItemAddedEvent):
        role = event.item.role
        text_content = event.item.text_content or ""
        interrupted = event.item.interrupted
        
        if role == "user":
            mode_label = "[TEXT]" if text_only else "[CONV]"
            logger.info(
                f"{mode_label} User message added to conversation: '{text_content[:100]}...' "
                f"(interrupted: {interrupted})"
            )
            if text_only:
                print(f"[TEXT] User: {text_content}")
        elif role == "assistant":
            mode_label = "[TEXT]" if text_only else "[LLM]"
            logger.info(
                f"{mode_label} Agent response added to conversation: '{text_content[:100]}...' "
                f"(interrupted: {interrupted}, length: {len(text_content)} chars)"
            )
            print(f"{mode_label} Agent response: {text_content[:200]}...")

    # Listen for speech creation (TTS generation) - only in voice mode
    if not text_only:
        @session.on("speech_created")
        def on_speech_created(event: SpeechCreatedEvent):
            logger.info(
                f"[TTS] Speech created - source: {event.source}, "
                f"user_initiated: {event.user_initiated}, "
                f"speech_handle: {event.speech_handle}"
            )
            print(f"[TTS] Speech created from {event.source}")

    # Listen for agent state changes
    @session.on("agent_state_changed")
    def on_agent_state_changed(event):
        logger.info(
            f"[AGENT_STATE] Changed from {event.old_state} to {event.new_state}"
        )
        print(f"[AGENT_STATE] {event.old_state} -> {event.new_state}")

    # Listen for user state changes
    @session.on("user_state_changed")
    def on_user_state_changed(event):
        logger.info(
            f"[USER_STATE] Changed from {event.old_state} to {event.new_state}"
        )
        print(f"[USER_STATE] {event.old_state} -> {event.new_state}")

    # Log room connection details
    logger.info(f"[ROOM] Starting agent session in room: {ctx.room.name}")
    logger.info(f"[ROOM] Room SID: {ctx.room.sid}")
    
    # Set up room event handlers to track audio reception
    @ctx.room.on("track_subscribed")
    def on_track_subscribed(
        track: rtc.Track,
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ):
        logger.info(
            f"[ROOM] Track subscribed - kind: {track.kind}, "
            f"participant: {participant.identity} ({participant.name}), "
            f"track_sid: {track.sid}"
        )
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            logger.info(f"[ROOM] Audio track subscribed - will receive audio from participant")

    @ctx.room.on("track_published")
    def on_track_published(
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ):
        logger.info(
            f"[ROOM] Track published - kind: {publication.kind}, "
            f"participant: {participant.identity} ({participant.name})"
        )

    # Start the session with appropriate configuration
    if text_only:
        logger.info("[SESSION] Starting AgentSession in text-only mode (LLM only)")
        await session.start(
            agent=Assistant(),
            room=ctx.room,
            room_options=room_io.RoomOptions(
                audio_input=False,
                audio_output=False,
            ),
        )
        logger.info("[SESSION] AgentSession started successfully in text-only mode")
    else:
        logger.info("[SESSION] Starting AgentSession with STT-LLM-TTS pipeline")
        await session.start(
            agent=Assistant(),
            room=ctx.room,
            room_options=room_io.RoomOptions(
                audio_input=room_io.AudioInputOptions(
                    noise_cancellation=lambda params: noise_cancellation.BVCTelephony()
                    if params.participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
                    else noise_cancellation.BVC(),
                ),
            ),
        )
        logger.info("[SESSION] AgentSession started successfully")

    # Join the room and connect to the user
    logger.info("[ROOM] Connecting agent to room")
    await ctx.connect()
    logger.info("[ROOM] Agent connected to room")


if __name__ == "__main__":
    cli.run_app(server)
