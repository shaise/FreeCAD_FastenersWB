# -*- coding: utf-8 -*-
"""
***************************************************************************
*   Copyright (c) 2013, 2014, 2015                                        *
*   Original code by:                                                     *
*   Ulrich Brammer <ulrich1a[at]users.sourceforge.net>                    *
*                                                                         *
*   This file is a supplement to the FreeCAD CAx development system.      *
*                                                                         *
*   This program is free software; you can redistribute it and/or modify  *
*   it under the terms of the GNU Lesser General Public License (LGPL)    *
*   as published by the Free Software Foundation; either version 2 of     *
*   the License, or (at your option) any later version.                   *
*   for detail see the LICENCE text file.                                 *
*                                                                         *
*   This software is distributed in the hope that it will be useful,      *
*   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
*   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
*   GNU Library General Public License for more details.                  *
*                                                                         *
*   You should have received a copy of the GNU Library General Public     *
*   License along with this macro; if not, write to the Free Software     *
*   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
*   USA                                                                   *
*                                                                         *
***************************************************************************
"""
from screw_maker import *


def makeULHCScrew(self, fa):
    """Create ultra low head cap screw"""
    SType = fa.baseType
    length = fa.calc_len
    dia = self.getDia(fa.calc_diam, False)
    P, d2, h1, h2, h3, r1, AF = fa.dimTable
    recess = self.makeHexRecess(AF, h2, True)
    dia_2 = dia / 2.0
    d2_2 = d2 / 2.0
    h1_2 = h1 / 2.0
    p1 = P * 0.6
    dia_2s = dia_2 - p1
    min_neck_rad = AF * 0.59
    if dia_2s < min_neck_rad:
        dia_2s = min_neck_rad

    fm = FSFaceMaker()
    fm.AddPoint(0.0, h1)
    fm.AddPoint(d2_2 - h1, h1)
    fm.AddPoint(d2_2, h1_2)
    fm.AddPoint(d2_2, 0.0)
    fm.AddPoint(dia_2s + r1, 0.0)
    fm.AddArc2(0.0, -r1, 90)
    fm.AddPoint(dia_2s, -h3)
    fm.AddPoint(dia_2, -h3 - p1)
    fm.AddPoint(dia_2, -length + p1)
    fm.AddPoint(dia_2s, -length)
    fm.AddPoint(0.0, -length)
    shape = self.RevolveZ(fm.GetFace())
    recess.translate(Base.Vector(0.0, 0.0, h1))
    shape = shape.cut(recess)
    if fa.Thread:
        thread_cutter = self.CreateBlindThreadCutter(dia, P, length)
        thread_cutter.translate(Base.Vector(0.0, 0.0, -h3))
        shape = shape.cut(thread_cutter)
    return shape
