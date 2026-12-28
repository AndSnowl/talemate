import asyncio
import pydantic
import structlog

from talemate import unsaved_images
from talemate.instance import get_agent
from talemate.server.websocket_plugin import Plugin
from talemate.scene_assets import AssetMeta
from talemate.world_state.manager import WorldStateManager

from .reference import ReferenceProgress, ReferenceStepError
from .schema import GenerationRequest, AnalysisRequest, VIS_TYPE

__all__ = [
    "VisualWebsocketHandler",
]

log = structlog.get_logger("talemate.server.visual")


class ImageSource(pydantic.BaseModel):
    """An image the page names: uploaded as base64, or an unsaved generation."""

    base64: str | None = None
    unsaved_id: str | None = None

    @pydantic.model_validator(mode="after")
    def exactly_one_source(self):
        if (self.base64 is None) == (self.unsaved_id is None):
            raise ValueError("give exactly one of base64 or unsaved_id")
        return self


class SetCoverImagePayload(ImageSource):
    pass


class GeneratePayload(pydantic.BaseModel):
    generation_request: GenerationRequest

    @pydantic.field_validator("generation_request")
    @classmethod
    def user_request(cls, request: GenerationRequest) -> GenerationRequest:
        # the Visual Library replays a stored request, automatic_source included
        request.automatic_source = None
        return request


class RegeneratePayload(GeneratePayload):
    pass


class SaveImagePayload(ImageSource):
    generation_request: GenerationRequest
    name: str | None = None
    reference: list[VIS_TYPE] | None = None


class DiscardUnsavedPayload(pydantic.BaseModel):
    unsaved_id: str


class AnalyzeAssetPayload(pydantic.BaseModel):
    asset_id: str
    prompt: str
    save: bool = False


class MarkAsReferencePayload(pydantic.BaseModel):
    asset_id: str


class UpdateArtStylePayload(pydantic.BaseModel):
    visual_style_template: str | None = None


class VisualWebsocketHandler(Plugin):
    router = "visual"

    async def handle_regenerate(self, data: dict):
        """
        Regenerate the image based on the context.
        """

        payload = RegeneratePayload(**data)
        visual = get_agent("visual")
        await visual.generate(payload.generation_request)

    async def handle_generate(self, data: dict):
        """
        Generate an image from a GenerationRequest.
        """
        payload = GeneratePayload(**data)
        visual = get_agent("visual")
        await visual.generate(payload.generation_request)

    async def handle_cover_image(self, data: dict):
        """
        Sets the cover image for a character and the scene.
        """

        payload = SetCoverImagePayload(**data)
        scene = self.scene
        # Legacy endpoint kept for backward compatibility (not used by new UI)
        try:
            asset = await self._add_image(payload)
        except FileNotFoundError:
            await self.signal_operation_failed(
                "The image is no longer available", failed_action="cover_image"
            )
            return
        scene.assets.cover_image = asset.id
        scene.emit_status()
        self.websocket_handler.request_scene_assets([asset.id])
        return

    async def _add_image(self, source: ImageSource):
        if source.unsaved_id is not None:
            return await unsaved_images.promote(
                self.scene, source.unsaved_id, AssetMeta()
            )
        return await self.scene.assets.add_asset_from_image_data(source.base64)

    async def handle_save_image(self, data: dict):
        """
        Saves an image as a scene asset and assigns AssetMeta from the
        GenerationRequest: an unsaved generation by id (moved into the
        library), or an image the page uploads as base64.
        """
        payload = SaveImagePayload(**data)
        scene = self.scene

        try:
            asset = await self._add_image(payload)
        except FileNotFoundError:
            await self.signal_operation_failed(
                "The image is no longer available", failed_action="save_image"
            )
            return

        # Populate AssetMeta from GenerationRequest
        meta = AssetMeta(
            name=payload.name,
            vis_type=payload.generation_request.vis_type,
            gen_type=payload.generation_request.gen_type,
            character_name=payload.generation_request.character_name,
            prompt=payload.generation_request.prompt,
            negative_prompt=payload.generation_request.negative_prompt,
            format=payload.generation_request.format,
            resolution=payload.generation_request.resolution,
            sampler_settings=payload.generation_request.sampler_settings,
            reference_assets=payload.generation_request.reference_assets,
        )

        # Set reference field if provided (e.g., for first generated cover/avatar)
        if payload.reference:
            meta.reference = payload.reference

        # Update asset meta and save to library.json
        scene.assets.update_asset_meta(asset.id, meta)

        # Notify frontend and update scene status
        scene.emit_status()
        self.websocket_handler.request_scene_assets([asset.id])
        await self.signal_operation_done(signal_only=True)

    async def handle_discard_unsaved(self, data: dict):
        """
        Deletes an unsaved generated image the page discarded from its queue.
        """
        payload = DiscardUnsavedPayload(**data)
        unsaved_images.discard_for_scene(self.scene, payload.unsaved_id)

    async def handle_analyze_asset(self, data: dict):
        """
        Analyzes an existing asset using the image analysis backend.
        """
        payload = AnalyzeAssetPayload(**data)
        visual = get_agent("visual")

        request = AnalysisRequest(
            prompt=payload.prompt,
            asset_id=payload.asset_id,
            save=payload.save,
        )

        await visual.analyze(request)

    async def handle_mark_as_reference(self, data: dict):
        """
        Prepares an asset as a reference candidate in the background,
        reporting each step as a mark_as_reference_progress reply.
        """
        payload = MarkAsReferencePayload(**data)
        visual = get_agent("visual")

        progress = ReferenceProgress(asset_id=payload.asset_id)

        async def report(update: ReferenceProgress):
            nonlocal progress
            progress = update
            self.websocket_handler.queue_put(
                {
                    "type": self.router,
                    "action": "mark_as_reference_progress",
                    **update.model_dump(mode="json"),
                }
            )

        async def run():
            try:
                await visual.mark_as_reference(payload.asset_id, on_progress=report)
            except (Exception, asyncio.CancelledError) as exc:
                log.error("mark_as_reference", error=str(exc))
                step = progress.step or "reference"
                error = (
                    ReferenceStepError(step=step, message="Cancelled")
                    if isinstance(exc, asyncio.CancelledError)
                    else ReferenceStepError.from_exception(step, exc)
                )
                await report(
                    progress.model_copy(
                        update={
                            "step": None,
                            "finished": True,
                            "errors": progress.errors + [error],
                        }
                    )
                )
                if isinstance(exc, asyncio.CancelledError):
                    raise

        await visual.run_tracked_task(f"mark_as_reference:{payload.asset_id}", run)

    async def handle_cancel_generation(self, data: dict):
        """
        Cancels the current image generation task.
        """
        visual = get_agent("visual")
        await visual.cancel_generation()

    async def handle_cancel_analysis(self, data: dict):
        """
        Cancels the current image analysis task.
        """
        visual = get_agent("visual")
        await visual.cancel_analysis()

    async def handle_update_art_style(self, data: dict):
        """
        Updates the visual style template in scene settings.
        """
        payload = UpdateArtStylePayload(**data)
        scene = self.scene
        manager = WorldStateManager(scene)

        await manager.update_scene_settings(
            visual_style_template=payload.visual_style_template
        )

        # Emit status to update the UI
        scene.emit_status()
        visual = get_agent("visual")
        if visual:
            await visual.emit_status()
