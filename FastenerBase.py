# -*- coding: utf-8 -*-
###############################################################################
#
#  FastenerBase.py
#
#  Copyright 2015 Shai Seger <shaise at gmail dot com>
#  BSP modifications (c) 2025-2026 Andrey Bekhterev <info at bekhterev dot in>
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU Lesser General Public
#  License as published by the Free Software Foundation; either
#  version 2 of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software
#  Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston,
#  MA 02110-1301, USA.
#
#
###############################################################################

from FreeCAD import Base
import FreeCAD
import FreeCADGui
import Part
import os
import math
import sys
from pathlib import Path
import DraftVecUtils
import re
import FSutils

translate = FreeCAD.Qt.translate

matchOuterButton = None
matchOuterButtonText = translate("FastenerBase", "Match for pass hole")
matchInnerButton = None
matchInnerButtonText = translate("FastenerBase", "Match for tap hole")
commandsToolbarText = translate("FastenerBase", "FS Commands")


FsUseGetSetState = ((FreeCAD.Version()[0] + "." + FreeCAD.Version()[1]) < "0.22") or (
    FreeCAD.Version()[5] == "LinkDaily"
)
FsDefaultMaterialParam = ["", "Standard/Default.FCMat", "System"]

# function to open a csv file and convert it to a dictionary
FsData = {}
FsTitles = {}
filelist = Path(FSutils.fsdatapath).glob("*.csv")
for fileitem in filelist:
    # FreeCAD.Console.PrintLog("reading " + str(item) + "\n")
    tables = FSutils.csv2dict(str(fileitem), fileitem.stem, fieldsnamed=True)
    for tablename in tables.keys():
        if tablename == "titles":
            FsTitles.update(tables[tablename])
        else:
            FsData[tablename] = tables[tablename]


class FSBaseObject:
    """Base Class for all fasteners."""

    def __init__(self, obj, attachTo):
        self.addBasicProperties(obj, attachTo)

    def addBasicProperties(self, obj, attachTo):
        if not hasattr(obj, "Offset"):
            obj.addProperty(
                "App::PropertyDistance", "Offset", "Parameters", translate("FastenerCmd", "Offset from surface")
            ).Offset = 0.0
        if not hasattr(obj, "OffsetAngle"):
            obj.addProperty(
                "App::PropertyAngle",
                "OffsetAngle",
                "Parameters",
                translate("FastenerCmd", "Attachment rotation offset"),
            ).OffsetAngle = 0.0
        if not hasattr(obj, "Invert"):
            obj.addProperty(
                "App::PropertyBool", "Invert", "Parameters", translate("FastenerCmd", "Invert fastener direction")
            ).Invert = False
        if not hasattr(obj, "BaseObject"):
            obj.addProperty(
                "App::PropertyXLinkSub", "BaseObject", "Parameters", translate("FastenerCmd", "Base object")
            ).BaseObject = attachTo

    def updateProps(self, obj):
        if hasattr(obj, "baseObject") and obj.getTypeIdOfProperty("baseObject") != "App::PropertyXLinkSub":
            linkedObj = obj.baseObject
            obj.removeProperty("baseObject")
            obj.addProperty(
                "App::PropertyXLinkSub", "BaseObject", "Parameters", translate("FastenerCmd", "Base object")
            ).BaseObject = linkedObj

    def migrateToUpperCase(self, obj):
        self.addBasicProperties(obj, None)
        if not hasattr(obj, "offset"):
            return  # quick return, already converted
        FreeCAD.Console.PrintLog("migrating fasteners to new names\n")
        for propName in obj.PropertiesList:
            lc = propName[0].lower()
            if lc != propName[0]:
                lcname = lc + propName[1:]
                if hasattr(obj, lcname):
                    # print ("migrating ", lcname, " to ", propName)
                    setattr(obj, propName, obj.getPropertyByName(lcname))
                    obj.removeProperty(lcname)


FSParam = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fasteners")
# GroupButtonMode: 0 = none, 1 = separate toolbar 2 = drop down buttons
GroupButtonMode = FSParam.GetInt("ScrewToolbarGroupMode", 1)


# fastener types


class FSFastenerType:
    def __init__(self, typeName, hasLength, lengthFixed):
        self.typeName = typeName
        self.hasLength = hasLength
        self.lengthFixed = lengthFixed
        self.items = []


FSFastenerTypeDB = {}


def FSAddFastenerType(typeName, hasLength=True, lengthFixed=True):
    FSFastenerTypeDB[typeName] = FSFastenerType(typeName, hasLength, lengthFixed)


def FSAddItemsToType(typeName, item):
    if typeName not in FSFastenerTypeDB:
        return
    FSFastenerTypeDB[typeName].items.append(item)


# common helpers


def FSScrewStr(obj):
    """Return the textual representation of the screw diameter x length
    + optional handedness ([M]<dia>x<len>[LH]), also accounting for
    custom size properties"""
    dia = obj.Diameter if obj.Diameter != "Custom" else obj.DiameterCustom
    if isinstance(dia, FreeCAD.Units.Quantity):
        dia = str(float(dia.Value)).rstrip("0").rstrip(".")
    length = obj.Length if obj.Length != "Custom" else obj.LengthCustom
    if isinstance(length, FreeCAD.Units.Quantity):
        length = str(float(length.Value)).rstrip("0").rstrip(".")
    desc = dia + "x" + length
    if obj.LeftHanded:
        desc += "LH"
    return desc


def FSShowError():
    """Show traceback of system error."""
    lastErr = sys.exc_info()
    tb = lastErr[2]
    tbnext = tb
    x = 10
    while tbnext is not None and x > 0:
        FreeCAD.Console.PrintError("At " + tbnext.tb_frame.f_code.co_filename + " Line " + str(tbnext.tb_lineno) + "\n")
        tbnext = tbnext.tb_next
        x = x - 1
    FreeCAD.Console.PrintError(str(lastErr[1]) + ": " + lastErr[1].__doc__ + "\n")



# fastener chach - prevent recreation of same fasteners
FSCache = {}


def FSGetKey(*args):
    key = "FS"
    for arg in args:
        if arg is not None:
            key = key + "|" + str(arg)
    if key in FSCache:
        FreeCAD.Console.PrintLog("Using cached shape for: " + key + "\n")
        return (key, FSCache[key])
    return (key, None)


# removes all cached fasteners with real thread
def FSCacheRemoveThreaded():
    for key in list(FSCache.keys()):
        if key.find("Thread:True") > 0:
            FreeCAD.Console.PrintLog("Removing cached shape: " + key + "\n")
            del FSCache[key]


# extruct the diameter code (metric/imperial) from the given string


def cleanDiamStr(m):
    """
    Clean dirty diameter string to be ready for dictionary.
    Example output: 'M3', '#8', '5/8in', '4 mm' and 'ST6.3' or 'G1/2'
    """
    res = re.findall(r"M[\d.]+|#\d+|[\d /]+in|[\d.]+ mm|ST[\d.]+|G[\d\-/]+", m)
    # FreeCAD.Console.PrintMessage(m + " -> " + res[0] + "\n")
    return res[0]


def MToFloat(m: str) -> float:
    """Convert a metric diameter string into a float."""
    return float(cleanDiamStr(m).lstrip("M"))


# accepts formats: 'Mx', '(Mx)' 'YYYMx' 'Mx-YYY'


def DiaStr2Num(DiaStr: str) -> float:
    """Convert a diameter string to a corresponding numeric value."""
    if DiaStr in FsData["DiaList"]:
        # handle named diameters, e.g: "#6", "G1/4", etc.
        dia = FsData["DiaList"][DiaStr][0]
    else:
        # handle metric/inch format, e.g: "M6", "ST 6.3, 1 1/4in etc"
        dia = FSutils.parseLength(DiaStr)
    return dia


# inch tolerant version of length string to number converter


def LenStr2Num(LenStr: str) -> float:
    """Convert a length string to a corresponding numeric value."""
    # inch diameters of format 'x y/z\"'
    if isinstance(LenStr, float) or isinstance(LenStr, int):
        return float(LenStr)
    if "in" in LenStr:
        components = LenStr.strip("in").split(" ")
        total = 0
        for item in components:
            if "/" in item:
                subcmpts = item.split("/")
                total += float(subcmpts[0]) / float(subcmpts[1])
            else:
                total += float(item)
        DiaFloat = total * 25.4
    # if there are no identifying unit chars, default to mm
    else:
        LenStr = LenStr.strip(" m()")
        DiaFloat = float(LenStr)
    return DiaFloat


def FSRemoveDigits(txt):
    res = ""
    for c in txt:
        if not c.isdigit():
            res += c
    return res


# get total count of a selected object taking arrays/links into account
def GetTotalObjectRepeats(obj):
    cnt = 1 if obj.Visibility else 0

    for parent in obj.InList:
        if parent.TypeId in ("App::LinkElement", "App::DocumentObjectGroup"):
            continue

        numreps = 0

        if parent.TypeId == "App::Part":
            if obj.Visibility:
                cnt -= 1  # obj has already been counted, without this we would count it twice
                numreps = 1
        elif parent.TypeId == "App::Link":
            if parent.ElementCount > 0:
                numreps = parent.VisibilityList.count(True)  # note: VisibilityList is a tuple
            else:
                numreps = 1
        # Draft clones and arrays:
        elif not hasattr(parent, "Proxy"):
            continue
        elif not hasattr(parent.Proxy, "Type"):
            continue
        elif parent.Proxy.Type == "Clone":
            numreps = 1
        elif parent.Proxy.Type in ("Array", "PathArray", "PointArray"):
            # All Link arrays (ortho, polar, circular, path and point) can be
            # expanded to control the visibility of individual elements via its
            # VisibilityList. A Link array that has never been expanded has an
            # empty VisibilityList so we need to check for that.
            if hasattr(parent, "VisibilityList") and parent.VisibilityList:
                numreps = parent.VisibilityList.count(True)
            # path arrays, point arrays and all Link arrays have a Count property:
            elif hasattr(parent, "Count"):
                numreps = parent.Count
            # non-Link ortho arrays:
            elif parent.ArrayType == "ortho":
                numreps = parent.NumberX * parent.NumberY * parent.NumberZ
            # non-Link polar arrays:
            elif parent.ArrayType == "polar":
                numreps = parent.NumberPolar
            # non-Link circular arrays are not handled.

        if numreps != 0:
            parentreps = GetTotalObjectRepeats(parent)
            # print('Parent:' + parent.Name + '/' + parent.TypeId + ', Reps:' + str(parentreps))
            cnt += numreps * parentreps

    return cnt


class FSFaceMaker:
    """
    A class for creating faces point by point on the x,z plane

    Attributes:
    edges (list): A list of edges defining the shape of the face.
    firstPoint (FreeCAD.Base.Vector or None): The first point of the face.
    lastPoint (FreeCAD.Base.Vector): The last point added to the face.
    """

    def __init__(self):
        """Initialize a new instance of FSFaceMaker."""
        self.Reset()

    def Reset(self):
        """
        Resets the state of the FSFaceMaker by clearing edges
        and resetting firstPoint.
        """
        self.edges = []
        self.firstPoint = None

    def AddPoint(self, x, z):
        """
        Adds a point (x, z) to the face, creating a line
        from the last point to the new point.
        """
        curPoint = FreeCAD.Base.Vector(x, 0, z)
        if self.firstPoint is None:
            self.firstPoint = curPoint
        else:
            self.edges.append(Part.makeLine(self.lastPoint, curPoint))
        self.lastPoint = curPoint
        # FreeCAD.Console.PrintLog("Add Point: " + str(curPoint) + "\n")

    def AddPointRelative(self, dx, dz):
        """Adds a point relative to the last point, creating a line."""
        if self.firstPoint is None:
            FreeCAD.Console.PrintError("FSFaceMaker.AddPointRelative: A start point has to be set previous")
            return
        else:
            curPoint = self.lastPoint + FreeCAD.Base.Vector(dx, 0, dz)
            self.edges.append(Part.makeLine(self.lastPoint, curPoint))
            self.lastPoint = curPoint
        # FreeCAD.Console.PrintLog("Add Point Rel: " + str(curPoint) + "\n")

    def StartPoint(self, x, z):
        """Resets the state and sets the starting point for the face."""
        self.Reset()
        self.AddPoint(x, z)

    def AddArc(self, x1, z1, x2, z2):
        """Adds an arc from the last point through (x1, z1) to (x2, z2)."""
        midPoint = FreeCAD.Base.Vector(x1, 0, z1)
        endPoint = FreeCAD.Base.Vector(x2, 0, z2)
        self.edges.append(Part.Arc(self.lastPoint, midPoint, endPoint).toShape())
        self.lastPoint = endPoint

    def AddArc2(self, xc, zc, a):
        """Adds an arc starting at last point, with a relative center and angle a."""
        # convert to radians
        a = math.radians(a)
        # get absolute center
        xac = self.lastPoint.x + xc
        zac = self.lastPoint.z + zc
        # start angle
        sa = math.atan2(-zc, -xc)
        # radius
        r = math.sqrt(xc * xc + zc * zc)
        # middle point
        sa += a / 2.0
        # FreeCAD.Console.PrintLog("ang1: " + str(math.degrees(sa)) + "\n")
        x1 = xac + r * math.cos(sa)
        z1 = zac + r * math.sin(sa)
        # end point
        sa += a / 2.0
        # FreeCAD.Console.PrintLog("ang2: " + str(math.degrees(sa)) + "\n")
        x2 = xac + r * math.cos(sa)
        z2 = zac + r * math.sin(sa)
        self.AddArc(x1, z1, x2, z2)

    def AddBSpline(self, *args):
        """
        Adds a B-Spline curve starting at last point through a
        sequence of points (x1,z1) (x2,z2) ... (xn,zn)
        Example: contour.AddBSpline(0, 0, 0, 1, 1, 0)
        """
        l = len(args)
        if l < 4 or (l & 1) == 1:
            FreeCAD.Console.PrintError("FSFaceMaker.AddBSpline: invalid num of args, must be even number >= 4")
            return
        pt = self.lastPoint
        pts = []
        pts.append(pt)
        for i in range(0, l, 2):
            pt = FreeCAD.Base.Vector(args[i], 0, args[i + 1])
            pts.append(pt)
        self.edges.append(Part.BSplineCurve(pts).toShape())
        self.lastPoint = pt

    def AddPoints(self, *args):
        """Adds points or arcs based on the number of arguments provided."""
        for arg in args:
            if len(arg) == 2:
                self.AddPoint(arg[0], arg[1])
            elif len(arg) == 3:
                self.AddArc2(arg[0], arg[1], arg[2])
            elif len(arg) == 4:
                self.AddArc(arg[0], arg[1], arg[2], arg[3])

    def GetWire(self) -> Part.Wire:
        """Returns a Part.Wire object representing the edges of the face."""
        return Part.Wire(self.edges)

    def GetClosedWire(self) -> Part.Wire:
        """
        Returns a closed Part.Wire object by adding a line from the last point
        to the first point.
        """
        self.edges.append(Part.makeLine(self.lastPoint, self.firstPoint))
        w = Part.Wire(self.edges)
        return w

    def GetFace(self) -> Part.Face:
        """Returns a Part.Face object representing the closed wire as a face."""
        w = self.GetClosedWire()
        return Part.Face(w)


def FSAutoDiameterM(holeObj, table, tablepos):
    res = "M5"
    if holeObj is not None and hasattr(holeObj, "Curve") and hasattr(holeObj.Curve, "Radius"):
        d = holeObj.Curve.Radius * 2
        mindif = 10.0
        for m in table:
            if tablepos == -1:
                dia = DiaStr2Num(m) + 0.1
            else:
                dia = table[m][tablepos] + 0.1
            if dia > d:
                dif = dia - d
                if dif < mindif:
                    mindif = dif
                    res = m
    return res


class FSViewProviderIcon:
    """A View provider for custom icon"""

    def __init__(self, obj):
        obj.Proxy = self
        self.Object = obj.Object

    def attach(self, obj):
        self.Object = obj.Object
        return

    def updateData(self, fp, prop):
        return

    def getDisplayModes(self, obj):
        modes = []
        return modes

    def setDisplayMode(self, mode):
        return mode

    def onChanged(self, vp, prop):
        return

    def loads(self, state):
        if state is not None:
            import FreeCAD

            doc = FreeCAD.ActiveDocument  # crap
            self.Object = doc.getObject(state["ObjectName"])

    def dumps(self):
        #        return {'ObjectName' : self.Object.Name}
        return None

    if FsUseGetSetState:  # compatibility with old versions
        FreeCAD.Console.PrintLog("Using old getstate/setstate system\n")

        def __setstate__(self, state):
            self.loads(state)

        def __getstate__(self):
            return self.dumps()


def IsCircularEdge(edge):
    return hasattr(edge, "Curve") and edge.Curve.isDerivedFrom("Part::GeomCircle")


def GetEdgeName(obj, edge, tol=1e-6):
    edgeNor = edge.Curve.normal(0)
    edgeCen = edge.Curve.Center
    edgeRad = edge.Curve.Radius
    i = 0
    for e in obj.Edges:
        i = i + 1
        if not IsCircularEdge(e):
            continue
        if not edgeNor.isEqual(e.Curve.normal(0), tol):
            continue
        if not edgeCen.isEqual(e.Curve.Center, tol):
            continue
        if not math.isclose(edgeRad, e.Curve.Radius, abs_tol=tol):
            continue
        return "Edge" + str(i)
    return None


def PositionDone(center, radius, done_list, tol=1e-6):
    """Check if the `position` of an edge is already processed by comparing
    its center and radius against data in a list
    """

    for itm in done_list:
        if center.isEqual(itm[0], tol) and math.isclose(radius, itm[1], abs_tol=tol):
            return True
    return False


def FSMoveToObject(ScrewObj_m, attachToObject, invert, offset, offsetAngle):
    Pnt1 = None
    Axis1 = None
    Axis2 = None
    s = attachToObject
    if hasattr(s, "Curve"):
        if hasattr(s.Curve, "Center"):
            Pnt1 = s.Curve.Center
            Axis1 = s.Curve.Axis
            # FreeCAD.Console.PrintMessage("center: "+ str(Pnt1) + "\n")
    if hasattr(s, "Surface"):
        # print 'the object is a face!'
        if hasattr(s.Surface, "Axis"):
            Axis1 = s.Surface.Axis

    if hasattr(s, "Point"):
        FreeCAD.Console.PrintLog("the object seems to be a vertex! " + str(s.Point) + "\n")
        Pnt1 = s.Point

    if Axis1 is not None:
        if invert:
            Axis1 = Base.Vector(0, 0, 0) - Axis1

        Pnt1 = Pnt1 + Axis1 * offset
        # FreeCAD.Console.PrintLog( "Got Axis1: " + str(Axis1) + "\n")
        Axis2 = Base.Vector(0.0, 0.0, 1.0)
        Axis2_minus = Base.Vector(0.0, 0.0, -1.0)

        # Calculate angle
        if Axis1 == Axis2:
            normvec = Base.Vector(1.0, 0.0, 0.0)
            result = 0.0
        else:
            if Axis1 == Axis2_minus:
                normvec = Base.Vector(1.0, 0.0, 0.0)
                result = math.pi
            else:
                # Calculate axis of rotation = normvec
                normvec = Axis1.cross(Axis2)
                normvec.normalize()  # Normalize for quaternion calculations
                # normvec_rot = normvec
                result = DraftVecUtils.angle(Axis1, Axis2, normvec)  # Angle calculation
        sin_res = math.sin(result / 2.0)
        cos_res = math.cos(result / 2.0)
        normvec.multiply(-sin_res)  # Calculation of the quaternion elements

        # FreeCAD.Console.PrintMessage( "Angle = "+ str(math.degrees(result)) + "\n")
        # FreeCAD.Console.PrintMessage("Normal vector: "+ str(normvec) + "\n")

        pl = FreeCAD.Placement()
        pl.Rotation = (normvec.x, normvec.y, normvec.z, cos_res)  # Rotation quaternion

        # FreeCAD.Console.PrintMessage("pl mit Rot: "+ str(pl) + "\n")
        ScrewObj_m.Placement = FreeCAD.Placement()
        ScrewObj_m.Placement.rotate(Base.Vector(0, 0, 0), Base.Vector(0, 0, 1), offsetAngle)
        ScrewObj_m.Placement.Rotation = pl.Rotation.multiply(ScrewObj_m.Placement.Rotation)
        ScrewObj_m.Placement.move(Pnt1)


##########################################################################################################
# Gui code
##########################################################################################################

if FSutils.isGuiLoaded():
    from PySide import QtCore, QtGui
    from FreeCAD import Gui

    def FSGetCommands(group="screws"):
        return FSCommands.getCommands(group)

    class FSGroupCommand:
        def __init__(self, cmds, menuText, toolTip):
            self.commands = cmds
            self.menuText = menuText
            self.toolTip = toolTip

        def GetCommands(self):
            # a tuple of command names that you want to group
            return tuple(self.commands)
            # return ('FSFlip', 'FSMove', 'FSSimple', 'FSFillet')

        def GetResources(self):
            return {"MenuText": self.menuText, "ToolTip": self.toolTip}

        def IsActive(self):
            return Gui.ActiveDocument is not None

        # def Activated(self, index): # index is an int in the range [0, len(GetCommands)

    class FSCommandList:
        def __init__(self):
            self.commands = {}

        def append(self, cmd, group="screws", subgroup=None):
            if group not in self.commands:
                self.commands[group] = []
            self.commands[group].append((cmd, subgroup))

        def getCommands(self, group):
            cmdlist = []
            cmdsubs = {}
            for cmd in self.commands[group]:
                command, subgroup = cmd
                if subgroup is not None and GroupButtonMode > 0:
                    if subgroup not in cmdsubs:
                        cmdsubs[subgroup] = []
                        # FreeCAD.Console.PrintLog("add subgroup " + subgroup + "\n")
                        if GroupButtonMode == 2:
                            cmdlist.append(subgroup)  # .replace(" ", ""))
                            cmdlist.append("Separator")
                    cmdsubs[subgroup].append(command)
                else:
                    cmdlist.append(command)
            for subcommand in cmdsubs:
                if GroupButtonMode == 2:
                    # FreeCAD.Console.PrintLog("add commands " + str(len(cmdsubs[subcommand])) + " - " + subcommand + "\n")
                    Gui.addCommand(
                        subcommand, FSGroupCommand(cmdsubs[subcommand], subcommand, subcommand)  # .replace(" ", ""),
                    )
                else:
                    cmdlist.append((subcommand, cmdsubs[subcommand], subcommand))  # .replace(" ", ""),
            return cmdlist

    FSCommands = FSCommandList()
    FSClassIcons = {}
    FSLastInvert = False

    def FSGetToolbarItem(tname, iname):
        """Get instance of a toolbar item."""
        mw = QtGui.QApplication.activeWindow()
        tb = None
        if mw is not None:
            for c in mw.children():
                if isinstance(c, QtGui.QToolBar) and c.windowTitle() == tname:
                    tb = c
                    break
            if tb is None:
                return None
            for c in tb.children():
                if isinstance(c, QtGui.QToolButton) and c.text() == iname:
                    return c
        return None


    def FSGetAttachableSelections(screwObj=None, parentObj=None):
        doc = FreeCAD.ActiveDocument
        asels = []
        screwName = None
        parentName = None
        if screwObj is not None:
            screwName = screwObj.Name
            parentObj = screwObj.getParentGeoFeatureGroup()
            if parentObj is not None:
                parentName = parentObj.Name
        elif parentObj is not None:
            parentName = parentObj.Name

        for selObj in Gui.Selection.getSelectionEx("", 0):
            objName = selObj.Object.Name
            if screwName == objName:
                continue
            positionDoneList = []  # list with sublists to store the center and radius
                                   # of processed edges to avoid duplicate fasteners
            for subName in selObj.SubElementNames:
                # Remove hasher data:
                if ";" in subName:
                    # Test code:
                    # Gui.Selection.getSelectionEx("", 0)[0].SubElementNames
                    # Return value examples:
                    # ('Part.Body.;Edge10;:Hf19,E.Edge10',)
                    # ('Part.Body.;#1a:1;:H-f28,E;:Hf28,E.Edge15',)
                    # ('Part.Body.;#16:1;:G#28;FUS;:H-f28:a,E;:Hf28,E.Edge10',)
                    # ('Part.Body.Pad.;#1d:1;:H-f28,F.Face7',)
                    # ('Part.Box.Edge10',)
                    # ('Part.Sketch.;g1;SKT.Edge1',)
                    tmp = subName.split(";")
                    subName = tmp[0] + tmp[-1].split(".")[-1]
                if screwName is not None and (screwName + ".") in subName:
                    continue
                if parentName is not None:
                    path = [objName] + subName.split(".")
                    if parentName in path:
                        path = path[path.index(parentName)+1:]
                        if len(path) > 1:
                            objName = path[0]
                            subName = ".".join(path[1:])

                obj = doc.getObject(objName)
                subShape = Part.getShape(obj, subName, needSubElement=True, noElementMap=True)

                # add explicitly selected edges
                if hasattr(subShape, "Curve"):
                    if not IsCircularEdge(subShape):
                        continue
                    if PositionDone(subShape.Curve.Center, subShape.Curve.Radius, positionDoneList):
                        continue
                    asels.append((obj, [subName]))
                    positionDoneList.append([subShape.Curve.Center, subShape.Curve.Radius])
                    FreeCAD.Console.PrintLog("Linking to " + objName + "[" + subName + "].\n")

                # add edges of selected faces
                elif isinstance(subShape, Part.Face):
                    outerEdgeList = subShape.OuterWire.Edges
                    objShape = Part.getShape(obj, subName, needSubElement=False, noElementMap=True)
                    for edge in subShape.Edges:
                        if not IsCircularEdge(edge):
                            continue
                        if PositionDone(edge.Curve.Center, edge.Curve.Radius, positionDoneList):
                            continue
                        for outerEdge in outerEdgeList:
                            if outerEdge.isSame(edge):
                                edge = None
                                break
                        if edge is None:
                            continue
                        edgeName = GetEdgeName(objShape, edge)
                        if edgeName is None:
                            continue
                        # Replace face name with edge name:
                        tmp = subName.split(".")[:-1] + [edgeName]
                        subName = ".".join(tmp)
                        asels.append((obj, [subName]))
                        positionDoneList.append([edge.Curve.Center, edge.Curve.Radius])
                        FreeCAD.Console.PrintLog("Linking to " + objName + "[" + subName + "].\n")
        if len(asels) == 0:
            asels.append(None)
        return asels

    ###############################################################################
    #                         Common actions on fasteners                         #
    ###############################################################################

    ################################ Flip command #################################


    class FSFlipCommand:
        """Flip Screw command"""

        def GetResources(self):
            icon = os.path.join(FSutils.iconPath, "IconFlip.svg")
            return {
                "Pixmap": icon,  # the name of a svg file available in the resources
                "MenuText": translate("FastenerBase", "Invert fastener"),
                "ToolTip": translate("FastenerBase", "Invert fastener orientation"),
            }

        def Activated(self):
            selObjs = self.GetSelection()
            if len(selObjs) == 0:
                return
            FreeCAD.ActiveDocument.openTransaction("Flip fastener")
            for selObj in selObjs:
                FreeCAD.Console.PrintLog("sel obj: " + str(selObj.Invert) + "\n")
                selObj.Invert = not selObj.Invert
            FreeCAD.ActiveDocument.recompute()
            FreeCAD.ActiveDocument.commitTransaction()
            return

        def IsActive(self):
            selObjs = self.GetSelection()
            return len(selObjs) > 0

        def GetSelection(self):
            screwObj = []
            for selobj in Gui.Selection.getSelectionEx():
                obj = selobj.Object
                # FreeCAD.Console.PrintLog("sel obj: " + str(obj) + "\n")
                if hasattr(obj, "Proxy") and isinstance(obj.Proxy, FSBaseObject):
                    if obj.BaseObject is not None:
                        screwObj.append(obj)
            return screwObj


    Gui.addCommand("Fasteners_Flip", FSFlipCommand())
    FSCommands.append("Fasteners_Flip", "command")

    ################################ Move command #################################


    class FSMoveCommand:
        """Move Screw command"""

        def GetResources(self):
            icon = os.path.join(FSutils.iconPath, "IconMove.svg")
            return {
                "Pixmap": icon,  # the name of a svg file available in the resources
                "MenuText": translate("FastenerBase", "Move fastener"),
                "ToolTip": translate("FastenerBase", "Move fastener to a new location"),
            }

        def Activated(self):
            selObj = self.GetSelection()
            if selObj[0] is None:
                return
            FreeCAD.ActiveDocument.openTransaction("Move fastener")
            selObj[0].BaseObject = selObj[1]
            FreeCAD.ActiveDocument.recompute()
            FreeCAD.ActiveDocument.commitTransaction()
            return

        def IsActive(self):
            screw_valid = False
            edge_valid = False
            for selObj in Gui.Selection.getSelectionEx():
                obj = selObj.Object
                if hasattr(obj, "Proxy") and isinstance(obj.Proxy, FSBaseObject):
                    screw_valid = True
                for subName in selObj.SubElementNames:
                    shape = obj.getSubObject(subName)
                    edge_valid = IsCircularEdge(shape)
            return screw_valid and edge_valid

        def GetSelection(self):
            screwObj = None
            edgeObj = None
            for selObj in Gui.Selection.getSelectionEx():
                obj = selObj.Object
                if hasattr(obj, "Proxy") and isinstance(obj.Proxy, FSBaseObject):
                    screwObj = obj
            aselects = FSGetAttachableSelections(screwObj)
            if len(aselects) > 0:
                edgeObj = aselects[0]
            return screwObj, edgeObj


    Gui.addCommand("Fasteners_Move", FSMoveCommand())
    FSCommands.append("Fasteners_Move", "command")

    ########################### Make Simple command ###############################


    class FSMakeSimpleCommand:
        """Move Screw command"""

        def GetResources(self):
            icon = os.path.join(FSutils.iconPath, "IconShape.svg")
            return {
                "Pixmap": icon,  # the name of a svg file available in the resources
                "MenuText": translate("FastenerBase", "Simplify shape"),
                "ToolTip": translate("FastenerBase", "Change object to simple non-parametric shape"),
            }

        def Activated(self):
            FreeCAD.ActiveDocument.openTransaction("Simplify fastener")
            for selObj in Gui.Selection.getSelectionEx():
                obj = selObj.Object
                FreeCAD.Console.PrintLog("sel shape: " + str(obj.Shape) + "\n")
                if isinstance(obj.Shape, (Part.Solid, Part.Compound)):
                    FreeCAD.Console.PrintLog("simplify shape: " + obj.Name + "\n")
                    cobj = FreeCAD.ActiveDocument.addObject("Part::Feature", obj.Label + "_Copy")
                    cobj.Shape = obj.Shape
                    Gui.ActiveDocument.getObject(obj.Name).Visibility = False
            FreeCAD.ActiveDocument.recompute()
            FreeCAD.ActiveDocument.commitTransaction()
            return

        def IsActive(self):
            if len(Gui.Selection.getSelectionEx()) > 0:
                return True
            return False


    Gui.addCommand("Fasteners_Simplify", FSMakeSimpleCommand())
    FSCommands.append("Fasteners_Simplify", "command")

    ############################ Restore command #################################


    class FSRestorePropertiesCommand:
        """Restore fastener proxies in legacy documents."""

        def GetResources(self):
            icon = os.path.join(FSutils.iconPath, "IconRestore.svg")
            return {
                "Pixmap": icon,
                "MenuText": translate("FastenerBase", "Restore fasteners"),
                "ToolTip": translate(
                    "FastenerBase",
                    "Restore fastener objects saved without the Fasteners workbench",
                ),
            }

        def Activated(self):
            doc = FreeCAD.ActiveDocument
            if doc is None:
                return

            to_restore = []
            for obj in doc.Objects:
                if hasattr(obj, "Invert") and hasattr(obj, "Type"):
                    if getattr(obj, "Proxy", None) is None:
                        to_restore.append(obj)

            if not to_restore:
                FreeCAD.Console.PrintMessage(
                    translate("FastenerBase", "No fasteners required restoration.\n")
                )
                return

            import FastenersCmd

            doc.openTransaction("Restore fasteners")
            for obj in to_restore:
                FastenersCmd.FSScrewObject(obj, obj.Type, None)
                FastenersCmd.FSViewProviderTree(obj.ViewObject)
                self._refresh_tree_icon(obj.ViewObject)
            doc.recompute()
            doc.commitTransaction()
            FreeCAD.Console.PrintMessage(
                translate(
                    "FastenerBase",
                    "Restored {0} fastener(s).\n",
                ).format(len(to_restore))
            )

        def IsActive(self):
            return Gui.ActiveDocument is not None


        @staticmethod
        def _refresh_tree_icon(view_obj):
            if view_obj is None:
                return

            refresh_icon = getattr(view_obj, "signalChangeIcon", None)
            if callable(refresh_icon):
                refresh_icon()
                return

            proxy = getattr(view_obj, "Proxy", None)
            if proxy and hasattr(proxy, "onChanged"):
                try:
                    proxy.onChanged(view_obj, "RestoredIcon")
                except Exception:  # pragma: no cover - best-effort refresh
                    pass


    Gui.addCommand("Fasteners_RestoreProperties", FSRestorePropertiesCommand())
    FSCommands.append("Fasteners_RestoreProperties", "command")

    ######################## MatchTypeInner/Outer commands ########################

    FSParam.SetBool("MatchOuterDiameter", False)


    class FSMatchTypeInnerCommand:
        def Activated(self):
            matchOuterButton = FSGetToolbarItem(commandsToolbarText, matchOuterButtonText)
            matchInnerButton = FSGetToolbarItem(commandsToolbarText, matchInnerButtonText)
            if matchOuterButton is not None:
                matchOuterButton.setChecked(False)
            if matchInnerButton is not None:
                matchInnerButton.setChecked(True)
            FSParam.SetBool("MatchOuterDiameter", False)
            FreeCAD.Console.PrintLog("Set auto diameter to match inner thread\n")

        def GetResources(self):
            return {
                "Pixmap": os.path.join(FSutils.iconPath, "IconMatchTypeInner.svg"),
                "MenuText": matchInnerButtonText,
                # ,'Checkable': True
                "ToolTip": translate("FastenerBase", "Match screws by inner thread diameter (Tap hole)"),
            }


    class FSMatchTypeOuterCommand:
        def Activated(self):
            matchOuterButton = FSGetToolbarItem(commandsToolbarText, matchOuterButtonText)
            matchInnerButton = FSGetToolbarItem(commandsToolbarText, matchInnerButtonText)
            if matchOuterButton is not None:
                matchOuterButton.setChecked(True)
            if matchInnerButton is not None:
                matchInnerButton.setChecked(False)
            FSParam.SetBool("MatchOuterDiameter", True)
            FreeCAD.Console.PrintLog("Set auto diameter to match outer thread\n")

        def GetResources(self):
            return {
                "Pixmap": os.path.join(FSutils.iconPath, "IconMatchTypeOuter.svg"),
                "MenuText": matchOuterButtonText,
                # ,'Checkable': False
                "ToolTip": translate("FastenerBase", "Match screws by outer thread diameter (Pass hole)"),
            }


    FreeCADGui.addCommand("Fasteners_MatchTypeInner", FSMatchTypeInnerCommand())
    FreeCADGui.addCommand("Fasteners_MatchTypeOuter", FSMatchTypeOuterCommand())
    FSCommands.append("Fasteners_MatchTypeInner", "command")
    FSCommands.append("Fasteners_MatchTypeOuter", "command")


    def InitCheckables():
        match_outer = FSParam.GetBool("MatchOuterDiameter")
        matchOuterButton = FSGetToolbarItem(commandsToolbarText, matchOuterButtonText)
        matchInnerButton = FSGetToolbarItem(commandsToolbarText, matchInnerButtonText)
        if matchOuterButton is not None:
            matchOuterButton.setCheckable(True)
            matchOuterButton.setChecked(match_outer)
        if matchInnerButton is not None:
            matchInnerButton.setCheckable(True)
            matchInnerButton.setChecked(not match_outer)


    ########################## Generate BOM command ###############################


    class FSMakeBomCommand:
        """Generate fasteners bill of material"""

        def GetResources(self):
            icon = os.path.join(FSutils.iconPath, "IconBOM.svg")
            return {
                "Pixmap": icon,
                # the name of a svg file available in the resources
                "MenuText": translate("FastenerBase", "Generate BOM"),
                "ToolTip": translate("FastenerBase", "Generate fasteners bill of material"),
            }

        def Activated(self):
            FreeCAD.ActiveDocument.openTransaction("Make fastener BOM")
            self.fastenerDB = {}
            sheet = FreeCAD.ActiveDocument.addObject("Spreadsheet::Sheet", "Fasteners_BOM")
            sheet.Label = translate("FastenerBase", "Fasteners_BOM")
            sheet.setColumnWidth("A", 300)
            sheet.set("A1", translate("FastenerBase", "Type"))
            sheet.set("B1", translate("FastenerBase", "Qty"))
            for obj in FreeCAD.ActiveDocument.Objects:
                name = FSRemoveDigits(obj.Name)
                # get total count
                cnt = GetTotalObjectRepeats(obj)
                FreeCAD.Console.PrintLog("Using method: Add" + obj.Name + "\n")
                method = getattr(self, "Add" + name, lambda x, y: "nothing")
                method(obj, cnt)
                # FreeCAD.Console.PrintLog('Add ' + str(cnt) + " " + obj.Name  + "\n")
            line = 2
            for fastener in sorted(self.fastenerDB.keys()):
                sheet.set("A" + str(line), fastener)
                sheet.set("B" + str(line), str(self.fastenerDB[fastener]))
                line += 1
            FreeCAD.ActiveDocument.commitTransaction()
            FreeCAD.ActiveDocument.recompute()
            return

        def AddFastener(self, fastener, cnt):
            if fastener in self.fastenerDB:
                self.fastenerDB[fastener] = self.fastenerDB[fastener] + cnt
            else:
                self.fastenerDB[fastener] = cnt

        def AddScrew(self, obj, cnt):
            desc = obj.Type + translate("FastenerBase", " Screw ") + FSScrewStr(obj)
            self.AddFastener(desc, cnt)

        def AddNut(self, obj, cnt):
            if hasattr(obj, "Type"):
                type = obj.Type
            else:
                type = "ISO4033"
            self.AddFastener(type + translate("FastenerBase", " Nut ") + obj.Diameter, cnt)

        def AddWasher(self, obj, cnt):
            self.AddFastener(obj.Type + translate("FastenerBase", " Washer ") + obj.Diameter, cnt)

        def AddThreadedRod(self, obj, cnt):
            desc = translate("FastenerBase", "Threaded Rod ") + FSScrewStr(obj)
            self.AddFastener(desc, cnt)

        def AddPressNut(self, obj, cnt):
            self.AddFastener(translate("FastenerBase", "PEM PressNut ") + obj.Diameter + "-" + obj.Tcode, cnt)

        def AddStandoff(self, obj, cnt):
            self.AddFastener(translate("FastenerBase", "PEM Standoff ") + obj.Diameter + "x" + obj.Length, cnt)

        def AddStud(self, obj, cnt):
            self.AddFastener(translate("FastenerBase", "PEM Stud ") + obj.Diameter + "x" + obj.Length, cnt)

        def AddPcbStandoff(self, obj, cnt):
            self.AddFastener(
                translate("FastenerBase", "PCB Standoff ") + obj.Diameter + "x" + obj.Width + "x" + obj.Length, cnt
            )

        def AddHeatSet(self, obj, cnt):
            self.AddFastener(translate("FastenerBase", "Heat Set Insert ") + obj.Diameter, cnt)

        def AddRetainingRing(self, obj, cnt):
            self.AddFastener(obj.Type + translate("FastenerBase", " Retaining Ring ") + obj.Diameter, cnt)

        def AddTSlot(self, obj, cnt):
            if obj.Type == "GN505.4":
                self.AddFastener(
                    obj.Type + translate("FastenerBase", " T-Slot Bolt ") + obj.Diameter + " " + obj.SlotWidth, cnt
                )
            else:
                self.AddFastener(
                    obj.Type + translate("FastenerBase", " T-Slot Nut ") + obj.Diameter + " " + obj.SlotWidth, cnt
                )

        def AddHexKey(self, obj, cnt):
            self.AddFastener(obj.Type + translate("FastenerBase", " Hex key ") + obj.Diameter + "mm", cnt)

        def AddNail(self, obj, cnt):
            self.AddFastener(obj.Type + translate("FastenerBase", " Nail ") + obj.Diameter, cnt)

        def AddPin(self, obj, cnt):
            self.AddFastener(obj.Type + translate("Fastenerbase", " Pin ") + obj.Diameter + "x" + obj.Length, cnt)

        def AddInsert(self, obj, cnt):
            self.AddFastener(obj.Type + translate("Fastenerbase", " Insert ") + obj.Diameter + "x" + str(obj.Length), cnt)


        def IsActive(self):
            return Gui.ActiveDocument is not None

    Gui.addCommand("Fasteners_BOM", FSMakeBomCommand())
    FSCommands.append("Fasteners_BOM", "command")

