from typing import Any

import httpx
import pystac
import rioxarray as rio
from cuiman.api.opener import JobResultOpenContext, JobResultOpener
from gavicore.models.core import Link


class Sen4CAPJobResultsOpener(JobResultOpener):
    async def accept_job_result(self, ctx: JobResultOpenContext) -> bool:
        output_value = ctx.output_value
        if not isinstance(output_value, Link):
            return False

        asset_name = (ctx.options or {}).get("asset_name")
        if not (isinstance(asset_name, str) and bool(asset_name)):
            return False

        stac_url = output_value.href
        return (
            stac_url.startswith(("http://", "https://"))
            and "/collections/" in stac_url
            and "/items/" in stac_url
        )

    async def open_job_result(self, ctx: JobResultOpenContext) -> Any:
        assert isinstance(ctx.output_value, Link)
        assert isinstance(ctx.output_value.href, str)

        # The job output is a link to a STAC item.
        stac_url: str = ctx.output_value.href

        # The desired asset's name
        asset_name = (ctx.options or {}).get("asset_name")
        assert isinstance(asset_name, str) and bool(asset_name)

        # The STAC item contains an assets dictionary, giving links to the
        # actual data which was generated. Again, the data item is a URL linking
        # to the actual data – in this case a TIFF file.
        with httpx.Client() as httpx_client:
            response = httpx_client.get(stac_url)
            response.raise_for_status()
            stac_json = response.json()
            stac_item = pystac.Item.from_dict(stac_json)

        s3_urls = {
            name: asset.extra_fields["alternate"]["s3"]["href"]
            for name, asset in stac_item.assets.items()
            if "s3" in asset.extra_fields.get("alternate", {})
        }
        if asset_name not in s3_urls:
            raise ValueError(
                f"Asset {asset_name!r} not found or has no S3 link. "
                f"Available assets: {', '.join(s3_urls) or 'none'}"
            )
        s3_url = s3_urls[asset_name]

        # Now we can use rasterio and xarray to open the output data file
        return rio.open_rasterio(s3_url)
