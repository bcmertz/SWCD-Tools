# --------------------------------------------------------------------------------
# Name:        Berm Analysis
# Purpose:     This tool creates a berm and calculates the potential backwater of
#              it. Users are able to add contour lines as well indicating depth.
#              If berm height isn't supplied then this tool calculates the maximum
#              useful height.
#
# License:     Contextual Copyleft AI (CCAI) License v1.0.
#              Full license in LICENSE file.
# --------------------------------------------------------------------------------

import arcpy

from helpers.features import is_empty
from helpers.layers import get_oid
from helpers.logging import log, warn
from helpers.parameter import raster_and_layer, sanitize, set_required_parameter
from helpers.parameter import validate_spatial_reference as validate
from helpers.rasters import pixel_type
from helpers.spatial import get_z_unit
from helpers.tool import EXTENSIONS, empty_workspace, license, reload_module
from helpers.tool import setup_environment as setup
from helpers.units import LINEAR_UNITS, SPATIAL_UNITS, Distance


class BermAnalysis:
    def __init__(self):
        """Define the tool (tool name is the name of the class)."""
        self.label = "Berm Analysis"
        self.description = "Model backwatered area from berm"
        self.category = "Terrain Modification"

    def getParameterInfo(self):
        """Define parameter definitions"""
        param0 = arcpy.Parameter(
            displayName="DEM",
            name="dem",
            datatype="GPRasterLayer",
            parameterType="Required",
            direction="Input")

        param1 = arcpy.Parameter(
            displayName="Z Unit",
            name="z_unit",
            datatype="GPString",
            parameterType="Required",
            direction="Input")
        param1.filter.list = list(SPATIAL_UNITS)

        param2 = arcpy.Parameter(
            displayName="Fill existing depressions?",
            name="fill",
            datatype="GPBoolean",
            parameterType="Optional",
            direction="Input")
        param2.value = True

        param3 = arcpy.Parameter(
            displayName="Output modified DEM?",
            name="out_dem",
            datatype="GPBoolean",
            parameterType="Optional",
            direction="Input")
        param3.value = False

        param4 = arcpy.Parameter(
            displayName="Analysis Area",
            name="analysis_area",
            datatype="GPExtent",
            parameterType="Required",
            direction="Input")
        param4.controlCLSID = '{15F0D1C1-F783-49BC-8D16-619B8E92F668}'

        param5 = arcpy.Parameter(
            displayName="Output Feature - Backwatered Area",
            name="out_features",
            datatype="DEFeatureClass",
            direction="Output")
        param5.parameterDependencies = [param0.name]
        param5.schema.clone = True

        param6 = arcpy.Parameter(
            displayName="Output Raster - Modified DEM",
            name="dem_output",
            parameterType="Optional",
            datatype="DEFeatureClass",
            direction="Output")
        param6.parameterDependencies = [param0.name]
        param6.schema.clone = True

        param7 = arcpy.Parameter(
            displayName="Berm",
            name="berm",
            datatype="GPFeatureLayer",
            parameterType="Required",
            direction="Input")
        param7.filter.list = ["Polyline"]
        param7.controlCLSID = '{60061247-BCA8-473E-A7AF-A2026DDE1C2D}' # allows line creation

        param8 = arcpy.Parameter(
            displayName="Process all berm features together?",
            name="combine",
            datatype="GPBoolean",
            parameterType="Optional",
            direction="Input")
        param8.value = True

        param9 = arcpy.Parameter(
            displayName="Specify berm height?",
            name="supply_berm_height",
            datatype="GPBoolean",
            parameterType="Optional",
            direction="Input")

        param10 = arcpy.Parameter(
            displayName="Max Berm Height",
            name="berm_height",
            datatype="GPLinearUnit",
            parameterType="Optional",
            direction="Input")

        param11 = arcpy.Parameter(
            displayName="Add depth contours?",
            name="contours",
            datatype="GPBoolean",
            parameterType="Optional",
            direction="Input")

        param12 = arcpy.Parameter(
            displayName="Contour interval",
            name="contour_interval",
            datatype="GPLinearUnit",
            parameterType="Optional",
            direction="Input")

        param13 = arcpy.Parameter(
            displayName="Output Contour Feature",
            name="contour_output",
            parameterType="Optional",
            datatype="DEFeatureClass",
            direction="Output")

        params = [param0, param1, param2, param3, param4, param5, param6, param7, param8, param9, param10, param11, param12, param13]
        return params

    def isLicensed(self):
        """Set whether the tool is licensed to execute."""
        return license([EXTENSIONS.Spatial])

    def updateParameters(self, parameters):
        # find z unit of raster based on vertical coordinate system
        #  - if there is none, let the user define it
        #  - if it exists, set the value and hide the parameter
        #  - if it doesn't exist show the parameter and set the value to None
        if not parameters[0].hasBeenValidated:
            if parameters[0].value:
                z_unit = get_z_unit(parameters[0].value)
                if z_unit is not None:
                    parameters[1].enabled = False
                    parameters[1].value = z_unit
                else:
                    parameters[1].enabled = True
                    parameters[1].value = None
            else:
                parameters[1].enabled = False
                parameters[1].value = None

        if not parameters[9].hasBeenValidated:
            if parameters[9].value:
                parameters[10].enabled = True
            else:
                parameters[10].enabled = False

        # default berm height
        if parameters[10].value is None:
            parameters[10].value = "6 FeetUS"

        # default contour interval
        if parameters[12].value is None:
            parameters[12].value = "1 FeetUS"

        # toggle option asking for output DEM
        if not parameters[8].hasBeenValidated:
            if parameters[8].value:
                parameters[3].enabled = True
                parameters[3].value = False
            else:
                parameters[3].enabled = False
                parameters[3].value = False

        # toggle asking for default contour interval and output
        if not parameters[11].hasBeenValidated:
            if parameters[11].value:
                parameters[12].enabled = True
                parameters[13].enabled = True
                if parameters[5].value:
                    parameters[13].value = parameters[5].valueAsText + "_contours_" + sanitize(parameters[12].valueAsText)
            else:
                parameters[12].enabled = False
                parameters[13].enabled = False
                parameters[13].value = None # clear its value so we don't overwrite existing features while disabled

        # toggle asking for dem output path
        if not parameters[3].hasBeenValidated:
            if parameters[3].value:
                parameters[6].enabled = True
                if parameters[5].value:
                    parameters[6].value = parameters[5].valueAsText + "_dem"
            else:
                parameters[6].enabled = False
                parameters[6].value = None

    def updateMessages(self, parameters):
        """Modify the messages created by internal validation for each tool parameter."""
        # make optional parameters[10,11] required based off of parameters[8]
        set_required_parameter(parameters[11].value, parameters[12])
        set_required_parameter(parameters[11].value, parameters[13])

        # toggle output dem
        set_required_parameter(parameters[3].value, parameters[6])

        validate(parameters)

    @reload_module(__name__)
    def execute(self, parameters, _messages):
        """The source code of the tool."""
        # Setup
        log("setting up project")
        project, active_map = setup()
        spatial_reference_name = active_map.spatialReference.name
        spatial_reference = arcpy.SpatialReference(spatial_reference_name)

        log("reading in parameters")
        dem, _ = raster_and_layer(parameters[0].value)
        z_unit = SPATIAL_UNITS[parameters[1].value].to_linear()
        fill_depressions = parameters[2].value
        output_dem = parameters[3].value
        extent = parameters[4].value
        output_file = parameters[5].valueAsText
        output_dem_path = parameters[6].valueAsText
        berms = parameters[7].value
        process_together = parameters[8].value
        # optionally specify berm height
        supply_berm_height_bool = parameters[9].value
        berm_unit = LINEAR_UNITS["Feet"]
        if supply_berm_height_bool:
            berm_measurement = Distance(parameters[10].valueAsText)
            berm_unit = berm_measurement.unit
        # optionally specify contour interval
        contour_bool = parameters[11].value
        contour_interval = Distance(parameters[12].valueAsText).to_unit(z_unit).length if contour_bool else None
        contour_output = parameters[13].valueAsText

        # set analysis extent
        arcpy.env.extent = extent

        # setup scratch variables
        log("creating scratch variables")
        scratch_zonal_statistics = arcpy.CreateScratchName("zon_stat", data_type="RasterDataset", workspace=arcpy.env.scratchGDB)
        scratch_dem_mask = arcpy.CreateScratchName("dem_mask", data_type="RasterDataset", workspace=arcpy.env.scratchGDB)
        scratch_mosaic_raster = arcpy.CreateScratchName("mos_ras", data_type="RasterDataset", workspace=arcpy.env.scratchGDB)
        scratch_contour = arcpy.CreateScratchName("contour", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)
        scratch_effective_berm = arcpy.CreateScratchName("effective_berm", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)
        scratch_output = arcpy.CreateScratchName("output", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)
        scratch_berm = arcpy.CreateScratchName("berm", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)
        scratch_raster_calculator = arcpy.CreateScratchName("calc", data_type="RasterDataset", workspace=arcpy.env.scratchGDB)

        log("creating output feature classes")
        # create flooded area output
        if not arcpy.Exists(output_file):
            out_name = output_file.split("\\")[-1]
            arcpy.management.CreateFeatureclass(
                out_path=arcpy.env.workspace,
                out_name=out_name,
                geometry_type="POLYGON",
                spatial_reference=spatial_reference
            )

        # create contour output
        if contour_bool and not arcpy.Exists(contour_output):
            out_name = contour_output.split("\\")[-1]
            arcpy.management.CreateFeatureclass(
                out_path=arcpy.env.workspace,
                out_name=out_name,
                geometry_type="POLYLINE",
                spatial_reference=spatial_reference
            )
            # add contour field
            arcpy.management.AddField(contour_output, "Contour", "DOUBLE")

        # add berm height field to berm fc
        berm_height_field = "height"
        if berm_height_field not in [f.name for f in arcpy.ListFields(berms)]:
            arcpy.management.AddField(berms, berm_height_field, "FLOAT", field_precision=255, field_scale=2)
        arcpy.management.AlterField(
            in_table=berms,
            field=berm_height_field,
            new_field_alias=f"Berm Height ({berm_unit})",
        )


        # get OID field name for berm fc
        oid_field = get_oid(berms)

        # get selected features in layer
        try:
            selection_set = berms.getSelectionSet()
            selection_tuple = tuple(selection_set)
            selection = "("+",".join([str(i) for i in selection_tuple])+")"
            expression = f"{arcpy.AddFieldDelimiters(berms,oid_field)} IN{selection}"
        except Exception:
            expression = "*"

        # iterate through berms
        with arcpy.da.UpdateCursor(berms, [oid_field, berm_height_field], expression, spatial_filter=extent.polygon) as cursor:
            for berm in cursor:
                # log to user
                oid_value = berm[0]
                log(f"-------------- processing berm, ID: {oid_value} --------------")

                # make a temporary feature layer to store the berm for zonal analysis
                log("creating temporary berm feature for analysis")
                where_clause = f'"{oid_field}" = {oid_value}'
                arcpy.analysis.Select(berms, scratch_berm, where_clause)

                # if berm height is supplied, add it to the lowest elevation to get the flat berm elevation
                scratch_oid = get_oid(scratch_berm)
                if supply_berm_height_bool:
                    # find minimum berm elevation
                    log("setting berm elevation")
                    out_raster = arcpy.sa.ZonalStatistics(
                        in_zone_data=scratch_berm,
                        zone_field=scratch_oid,
                        in_value_raster=dem,
                        statistics_type="MINIMUM",
                    )
                    out_raster.save(scratch_dem_mask)
                    berm_elevation = Distance(out_raster.minimum, z_unit).to_unit(berm_unit).length

                    # clip original dem to berm area
                    log("clipping dem to berm")
                    out_raster = arcpy.sa.ExtractByMask(
                        in_raster=dem,
                        in_mask_data=scratch_berm,
                        extraction_area="INSIDE",
                    )
                    out_raster.save(scratch_dem_mask)

                    # adjust elevations under berm to berm elevation, leave alone higher ones
                    # if DEM > berm elev, keep, else use berm elev
                    log("adjusting dem to berm elevations")
                    output_raster = arcpy.sa.Con(
                        in_conditional_raster=scratch_dem_mask,
                        in_true_raster_or_constant=scratch_dem_mask,
                        in_false_raster_or_constant=berm_elevation,
                        where_clause=f"VALUE > {berm_elevation}"
                    )
                    output_raster.save(scratch_zonal_statistics)
                else:
                    # zonal statistics
                    log("creating max berm height raster")

                    out_raster = arcpy.sa.ZonalStatistics(
                        in_zone_data=scratch_berm,
                        zone_field=scratch_oid,
                        in_value_raster=dem,
                        statistics_type="MAXIMUM",
                    )
                    out_raster.save(scratch_zonal_statistics)

                # mosaic to new raster
                log("mosaic to new raster")
                arcpy.management.MosaicToNewRaster(
                    input_rasters=[dem, scratch_zonal_statistics],
                    output_location=arcpy.env.scratchGDB,
                    raster_dataset_name_with_extension=scratch_mosaic_raster.split("\\")[-1],
                    pixel_type=pixel_type(dem),
                    number_of_bands=dem.bandCount,
                    mosaic_method="LAST",
                    mosaic_colormap_mode="FIRST"
                )

                # fill mosaic
                log("filling mosaic")
                scratch_fill_mosaic = arcpy.sa.Fill(
                    in_surface_raster=scratch_mosaic_raster,
                    z_limit=None
                )

                if fill_depressions:
                    # fill pre-exisiting depressions
                    log("filling depressions in original DEM")
                    scratch_fill_dem = arcpy.sa.Fill(
                        in_surface_raster=dem,
                        z_limit=None
                    )

                    # raster calculator
                    log("calculate elevation differences")
                    scratch_raster_calculator = scratch_fill_mosaic - scratch_fill_dem
                else:
                    # raster calculator
                    log("calculate elevation differences")
                    calc = scratch_fill_mosaic - dem
                    calc.save(scratch_raster_calculator)

                if contour_bool:
                    log("calculating contours")
                    arcpy.sa.Contour(
                        in_raster=scratch_raster_calculator,
                        out_polyline_features=scratch_contour,
                        contour_interval=contour_interval,
                        base_contour=0,
                    )

                    # append contour outputs contour_output
                    log("appending contour output to feature class")
                    arcpy.management.Append(scratch_contour, contour_output, "NO_TEST")

                # con
                log("find all positive values")
                scratch_con = arcpy.sa.Con(
                    in_conditional_raster=scratch_raster_calculator,
                    in_true_raster_or_constant=1,
                    in_false_raster_or_constant=None,
                    where_clause="VALUE <> 0"
                )

                # raster to polygon
                log("raster to polygon")
                arcpy.conversion.RasterToPolygon(
                    in_raster=scratch_con,
                    out_polygon_features=scratch_output,
                    simplify="SIMPLIFY",
                    raster_field="Value",
                    create_multipart_features="SINGLE_OUTER_PART",
                    max_vertices_per_feature=None
                )

                # append output polygon to output_file
                log("appending output to output feature class")
                arcpy.management.Append(scratch_output, output_file, "NO_TEST")

                # get berm height if not supplied
                if not supply_berm_height_bool:
                    log("calculating berm height")
                    arcpy.analysis.Clip(
                        in_features=scratch_berm,
                        clip_features=scratch_output,
                        out_feature_class=scratch_effective_berm,
                        cluster_tolerance=None
                    )
                    if is_empty(scratch_effective_berm):
                        warn(f"berm ID {oid_value} created no backwatered area, cannot calculate height")
                    else:
                        berm_raster = arcpy.sa.ZonalStatistics(
                            in_zone_data=scratch_effective_berm,
                            zone_field="OBJECTID",
                            in_value_raster=dem,
                            statistics_type="RANGE",
                        )
                        berm_measurement = Distance(berm_raster.maximum, z_unit).to_unit(berm_unit)
                        log("berm height: ", berm_measurement)

                # add height to berm
                if berm_measurement:
                    log("adding berm height to berm feature attribute table")
                    berm[1] = berm_measurement.length
                    cursor.updateRow(berm)

        # finish up
        log("finishing up")
        active_map.addDataFromPath(output_file)
        if contour_bool:
            active_map.addDataFromPath(contour_output)
        if output_dem:
            # copy mosaic to output_dem_path and add to map
            arcpy.management.CopyRaster(scratch_mosaic_raster, output_dem_path)
            active_map.addDataFromPath(output_dem_path)

        # cleanup
        log("deleting unneeded data")
        empty_workspace(arcpy.env.scratchGDB, keep=[])

        # save project
        log("saving project")
        project.save()
