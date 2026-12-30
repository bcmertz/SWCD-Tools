# --------------------------------------------------------------------------------
# Name:        Bankfull Width
# Purpose:     This tool finds the bankfull width of a stream.
#
# License:     Contextual Copyleft AI (CCAI) License v1.0.
#              Full license in LICENSE file.
# --------------------------------------------------------------------------------
import arcpy

from helpers.logging import log
from helpers.parameter import validate_spatial_reference as validate
from helpers.tool import (
    EXTENSIONS,
    empty_workspace,
    license,
    reload_module,
)
from helpers.tool import setup_environment as setup
from helpers.units import Distance


class BankfullWidth:
    def __init__(self):
        """Define the tool (tool name is the name of the class)."""
        self.label = "Bankfull Width"
        self.description = "Calculate bankfull width raster"
        self.category = "Fluvial Geomorphology"

    def getParameterInfo(self):
        """Define parameter definitions"""
        param0 = arcpy.Parameter(
            displayName="Bankfull Polygon",
            name="bankfull_polygon",
            datatype="GPFeatureLayer",
            parameterType="Required",
            direction="Input")
        param0.filter.list = ["Polygon"]
        param0.controlCLSID = '{60061247-BCA8-473E-A7AF-A2026DDE1C2D}' # allows polygon creation

        param1 = arcpy.Parameter(
            displayName="Stream Line",
            name="stream",
            datatype="GPFeatureLayer",
            parameterType="Required",
            direction="Input")
        param1.filter.list = ["Polyline"]
        param1.controlCLSID = '{60061247-BCA8-473E-A7AF-A2026DDE1C2D}' # allows line creation

        param2 = arcpy.Parameter(
            displayName="Analysis Area",
            name="analysis_area",
            datatype="GPExtent",
            parameterType="Optional",
            direction="Input")
        param2.controlCLSID = '{15F0D1C1-F783-49BC-8D16-619B8E92F668}'

        param3 = arcpy.Parameter(
            displayName="Sample spacing",
            name="threshold",
            datatype="GPLinearUnit",
            parameterType="Required",
            direction="Input")
        param3.value = "20 Meters"

        param4 = arcpy.Parameter(
            displayName="Output Features",
            name="out_features",
            datatype="DEFeatureClass",
            direction="Output")
        param4.parameterDependencies = [param0.name]
        param4.schema.clone = True

        params = [param0, param1, param2, param3, param4]
        return params

    def updateParameters(self, _parameters):
        return

    def isLicensed(self):
        """Set whether the tool is licensed to execute."""
        return license([EXTENSIONS.Spatial])

    def updateMessages(self, parameters):
        """Modify the messages created by internal validation for each tool parameter."""
        validate(parameters)

    @reload_module(__name__)
    def execute(self, parameters, _messages):
        """The source code of the tool."""
        # Setup
        log("setting up project")
        project, active_map = setup()

        # read in parameters
        bankfull = parameters[0].value
        streams = parameters[1].value
        extent = parameters[2].value
        width = Distance(parameters[3].valueAsText)
        area_unit = width.unit.to_areal()
        output_file = parameters[4].valueAsText

        # set analysis extent
        if extent:
            arcpy.env.extent = extent

        # create scratch layers
        log("creating scratch layers")
        scratch_points = arcpy.CreateScratchName("points", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)
        scratch_thiessen = arcpy.CreateScratchName("thiessen", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)
        scratch_segments = arcpy.CreateScratchName("segments", data_type="FeatureClass", workspace=arcpy.env.scratchGDB)

        # generate points along lines
        log("generating sample points")
        arcpy.management.GeneratePointsAlongLines(
            Input_Features=streams,
            Output_Feature_Class=scratch_points,
            Point_Placement="DISTANCE",
            Distance=f"{width.length} {width.unit}",
            Include_End_Points="END_POINTS",
            Add_Chainage_Fields="ADD_CHAINAGE",
            Distance_Field=None,
            Distance_Method="PLANAR"
        )

        # create thiessen polygons
        log("creating voronoi polygons")
        arcpy.analysis.CreateThiessenPolygons(
            in_features=scratch_points,
            out_feature_class=scratch_thiessen
        )

        # clip polygons to bankfull polygon
        log("clipping polygons to bankfull area")
        arcpy.analysis.Clip(
            in_features=scratch_thiessen,
            clip_features=bankfull,
            out_feature_class=scratch_segments,
            cluster_tolerance=None
        )

        # add width and area fields
        log("adding width and area field")
        width_field = "width"
        area_field = "area"
        arcpy.management.AddField(scratch_segments, width_field, "FLOAT")
        arcpy.management.AddField(scratch_segments, area_field, "FLOAT")

        # calculate areal geometry attributes
        log("calculating polygon area")
        arcpy.management.CalculateGeometryAttributes(
            in_features=scratch_segments,
            geometry_property=[[area_field, "AREA_GEODESIC"]],
            area_unit=area_unit,
        )

        # calculate field - width / point spacing -> output width unit
        log("calculating polygon width")
        arcpy.management.CalculateField(
            in_table=scratch_segments,
            field=width_field,
            expression=f"!{area_field}! / {width.length}",
            expression_type="PYTHON3",
        )

        # polygon to raster
        log("converting polygon to output raster")
        arcpy.conversion.PolygonToRaster(
            in_features=scratch_segments,
            value_field=width_field,
            out_rasterdataset=output_file,
            cellsize=1,
        )

        # add results to map
        log("adding results to map")
        distance_raster = active_map.addDataFromPath(output_file)

        # update raster symbology
        log("updating raster symbology")
        sym = distance_raster.symbology
        if hasattr(sym, 'colorizer'):
            if sym.colorizer.type != "RasterStretchColorizer":
                sym.updateColorizer("RasterStretchColorizer")
            sym.colorizer.colorRamp = project.listColorRamps("Red to Blue Diverging, Bright")[0]
            distance_raster.symbology = sym

        # save and exit program successfully
        log("saving project")
        project.save()

        # cleanup
        log("deleting unneeded data")
        empty_workspace(arcpy.env.scratchGDB, keep=[])
        empty_workspace(arcpy.env.scratchFolder, keep=[])
