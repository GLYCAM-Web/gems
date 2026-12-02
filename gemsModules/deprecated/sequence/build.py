#!/usr/bin/env python3
import os
import subprocess
from pathlib import Path

import gmml2
from gemsModules.deprecated.project import projectUtilPydantic as projectUtils
from gemsModules.deprecated.sequence import io as sequenceio
from gemsModules.deprecated.common import services as commonservices

from gemsModules.deprecated.common.logic import writeStringToFile
from gemsModules.deprecated.common.loggingConfig import loggers, createLogger

from gemsModules.deprecated.sequence import projects as sequenceProjects


if loggers.get(__name__):
    pass
else:
    log = createLogger(__name__)


def zip_toplevel_dir_wrapper(project_dir: str, project_zipname: str, include_paths: list=None, exclude_patterns: list=None):
    log.debug("zip_toplevel_dir_wrapper() was called.")
    log.debug(f"project_dir: {project_dir}")
    log.debug(f"project_zipname: {project_zipname}")
    wrapper_script = Path(__file__).parent / "zip_wrapper.sh"
    
    # execute the wrapper script with the provided arguments using subprocess
    result = subprocess.run([str(wrapper_script), project_dir, project_zipname], check=True)
    log.debug(f"Zip creation script executed with return code: {result.returncode}")
    
    # Check if the zip file was created successfully
    zip_path = os.path.join(project_dir, project_zipname)
    if os.path.exists(zip_path):
        log.debug(f"Zip file created successfully: {zip_path}")
        
def updateBuild(buildState, buildDir, subDirectory, thisProjectDir, thisServiceDir, thisSeqID, thisBuildStrategyID, thisTransaction):
    # buildDir is either New_Builds/ or Existing_Builds/
    sequenceProjects.createSymLinkInRequestedStructures(
        thisProjectDir, buildDir, subDirectory
    )

    if buildState.isDefaultStructure:
        sequenceProjects.addBuildFolderSymLinkForDefaultConformer(
            thisProjectDir, buildDir, subDirectory
        )

    if buildState.isGlobalDefaultStructure:
        sequenceProjects.addSequenceFolderSymLinkToDefaultBuild(
            thisServiceDir, thisSeqID, thisBuildStrategyID, subDirectory
        )

        sequenceProjects.addSequenceBuildStrategyFolderSymLinkToDefaultBuild(
            thisServiceDir, thisSeqID, thisBuildStrategyID, subDirectory
        )

    # Needs to be Requested_Structres/. Need to add conformerID separately.
    # sequenceProjects.addResponse(buildState, thisTransaction, conformerID, buildState.conformerLabel)
    # This probably needs work
    sequenceProjects.registerBuild(buildState, thisTransaction)

def checkBuilds(thisTransaction):
    # get info from the transaction and check sanity
    
    log.debug("About to get build informaion from the transaction")
    log.debug("Working on the Build States now.")
    theseBuildStates = thisTransaction.getIndividualBuildDetailsOut()
    if theseBuildStates is None or not len(theseBuildStates):
        log.error(
            "Got all the way to buildEach3DStructureInStructureInfo without any buildStates"
        )
        thisTransaction.generateCommonParserNotice(
            noticeBrief="GemsError",
            additionalInfo={
                "hint": "No buildStates accessible from structureBuildDetails"
            },
        )
        return False
    else:
        return theseBuildStates


def buildEach3DStructureInStructureInfo(thisTransaction: sequenceio.Transaction):
    log.info("buildEach3DStructureInStructureInfo() was called.")
    needToInstantiateCarbohydrateBuilder = True
    theseBuildStates = checkBuilds(thisTransaction)
    if not theseBuildStates:
        return
    
    log.debug("Working on getting other data now.")
    try:
        theStructureBuildInfo = thisTransaction.getStructureBuildInfoOut()
        if theStructureBuildInfo.indexOrderedSequence == "":
            theStructureBuildInfo.setSequence(
                thisTransaction.getSequenceVariantOut("indexOrdered")
            )
            theStructureBuildInfo.setSeqId(theStructureBuildInfo.indexOrderedSequence)
        thisBuildStrategyID = theStructureBuildInfo.getBuildStrategyID()
        thisSeqID = thisTransaction.getSeqIdOut()
        if thisSeqID != theStructureBuildInfo.getSeqId():
            error = "Seq IDs do not match in project and build details."
            log.error("error")
            log.error("     project  : " + str(thisSeqID))
            log.error("     build details  : " + str(theStructureBuildInfo.getSeqId()))
            return
        thisPuuID = thisTransaction.getPuuIDOut()
        thisProjectDir = thisTransaction.getProjectDirOut()
        thisProject = thisTransaction.transaction_out.project
        thisServiceDir = thisProject.service_dir
    except Exception as error:
        message = "Something went wrong getting the other data.  The following is from Python."
        log.error(message)
        log.error(error)
        with open(
            os.path.join(buildState.getAbsoluteConformerPath(), "error.json")
        ) as f:
            edict = {"error": str(error), "message": message}
        raise error

    # Process the build states, updating Existing Builds first.
    newBuildsOnly = []
    log.debug("About to process the build states.")
    for buildState in theseBuildStates:
        log.debug("Checking if a structure has been built in this buildState: ")
        log.debug("buildState: ")
        log.debug(buildState.json(indent=2))

        if sequenceProjects.currentBuildStructureExists(buildState, thisTransaction):
            #        if sequenceProjects.structureExists(buildState, thisTransaction, thisBuildStrategyID):
            # Nothing in Sequence/ needs to change. In Builds/ProjectID/
            # add symLink in Existing to Sequences/SequenceID/defaults/All_builds/conformerID.
            log.debug("Found an existing structure for " + buildState.structureDirectoryName)
            buildDir = "Existing_Builds/"
            buildState.setIsNewBuild(False)
            buildState.setAbsoluteConformerPath(buildDir)
            sequenceProjects.addBuildFolderSymLinkToExistingConformer(
                thisServiceDir, thisSeqID, thisBuildStrategyID, thisPuuID, buildState.structureDirectoryName
            )
            updateBuild(
                buildState,
                buildDir,
                buildState.structureDirectoryName,
                thisProjectDir,
                thisServiceDir,
                thisSeqID,
                thisBuildStrategyID,
                thisTransaction
            )
        else:
            newBuildsOnly.append(buildState)
        
    if len(newBuildsOnly) == 0:
        log.debug("No new builds to process, zipping the top level project directory.")
        thisTransaction.build_outgoing_string()
        outgoingPath = os.path.join(thisProjectDir, "logs", "response.json")
        log.debug("Updating response.json for existing builds: " + outgoingPath)
        writeStringToFile(thisTransaction.outgoing_string, outgoingPath)

        # Normally MD_Utils handles this, but if no new builds are created, then it never gets called.
        # So we do it here when there are no new builds.
        zip_toplevel_dir_wrapper(
            thisProjectDir,
            f"CB_project_{thisPuuID[:8]}_all.zip", # TODO: remove -gm when ListRBuild test is satisfied.
        )
        log.debug("Zipped the top level project directory.")
        # TODO: Also write to zip-details.log here.
        # Count "Simulation finished normally" for each requested build, if len(theseBuildStates) == countNormallyFinished. If equal then we can say done/ otherwise just write
    else:
        # Now go through the new builds.
        log.debug("Now processing the new builds.")    
        for buildState in newBuildsOnly:
            log.debug("Processing a new buildState: ")
            log.debug("buildState: ")
            log.debug(buildState.json(indent=2))    
            log.debug("Need to build this structure: " + buildState.structureDirectoryName)
            if needToInstantiateCarbohydrateBuilder:
                # Only ever do this once.
                needToInstantiateCarbohydrateBuilder = False
                # ## the following should probably use the indexOrdered sequence, but that doesn't work...
                inputSequence = thisTransaction.getSequenceVariantOut("indexOrdered")
                log.debug("About to getCbBuilderForSequence: " + inputSequence)
                try:
                    builder = getCbBuilderForSequence(inputSequence)
                except Exception as error:
                    message = (
                        "Something went wrong in gems when creating the carbohydrate."
                    )
                    log.error(message)
                    log.error(error)
                    with open(
                        os.path.join(
                            buildState.getAbsoluteConformerPath(), "error.json"
                        )
                    ) as f:
                        edict = {"error": str(error), "message": message}
                    raise error

            buildDir = "New_Builds/"
            buildState.setIsNewBuild(True)
            buildState.setAbsoluteConformerPath(buildDir)
            outputDirPath = buildState.getAbsoluteConformerPath()
            sequenceProjects.createConformerDirectoryInBuildsDirectory(
                thisProjectDir, buildState.structureDirectoryName
            )
            # TODO - one day, the path on a compute node might differ from the website path
            log.debug(
                "Absolute Conformer Path for this New Build: "
                + buildState.getAbsoluteConformerPath()
            )
            theJsonObject = buildState.json(indent=2, by_alias=True)
            log.debug("The build state for this New Build, after initializing, is  ")
            log.debug(theJsonObject)
            try:
                writeStringToFile(
                    theJsonObject, os.path.join(outputDirPath, "info.json")
                )
                log.debug("just wrote info.json.")
                
            except Exception as error:
                message = "There was an error writing the build state to a file: "
                log.error(error)
                with open(
                    os.path.join(buildState.getAbsoluteConformerPath(), "error.json")
                ) as f:
                    edict = {"error": str(error), "message": message}
                raise error
            
            build3DStructure(buildState, thisTransaction, outputDirPath, builder)
            
            log.debug(
                "The value of mdMinimise in transaction_in is: "
                + str(thisTransaction.transaction_in.mdMinimize)
            )
            if thisTransaction.transaction_in.mdMinimize is True:
                sequenceProjects.addSequenceFolderSymLinkToNewBuild(
                    thisServiceDir,
                    thisSeqID,
                    thisBuildStrategyID,
                    thisPuuID,
                    buildState.structureDirectoryName,
                )
            
            updateBuild(
                buildState,
                buildDir,
                buildState.structureDirectoryName,
                thisProjectDir,
                thisServiceDir,
                thisSeqID,
                thisBuildStrategyID,
                thisTransaction
            )

        thisTransaction.build_outgoing_string()
        outgoingPath = os.path.join(thisProjectDir, "logs", "response.json")
        log.debug("Updating response.json for new builds: " + outgoingPath)
        writeStringToFile(thisTransaction.outgoing_string, outgoingPath)

# TODO: Replace this with more generically useful: build3DStructure(transaction, service)
# Needs to work whether default structure or specific rotamers are requested.

# @brief Creates a jobsubmission for Amber. Submits that. Updates the transaction to reflect this.
#   @param Transaction thisTransaction
#   @param Service service (optional)
def build3DStructure(
    buildState: sequenceio.Single3DStructureBuildDetails,
    thisTransaction: sequenceio.Transaction,
    outputDirPath: str,
    builder,
):
    log.info("build3DStructure() was called.")
    log.debug("outputDirPath: " + outputDirPath)
    log.debug("the build state is: ")
    log.debug(buildState)
    try:
        pUUID = projectUtils.getProjectpUUID(thisTransaction.transaction_out.project)
        ##sequence = getSequenceFromTransaction(thisTransaction)
    except Exception as error:
        log.error("Problem finding the project pUUID in the transaction: " + str(error))
        raise error
    thisEvaluation = (
        thisTransaction.transaction_out.entity.outputs.sequenceEvaluationOutput
    )
    thisBuildOptions = thisEvaluation.buildOptions
    if thisBuildOptions is None:
        thisBuildOptions = sequenceio.TheBuildOptions()
    gmmlConformerInfo = populateGMMLConformerInfoStruct(buildState)
    try:
        # If this is default, set the output path, otherwise use what was passed in.
        carbBuilder = getCbBuilderForSequence(
            thisTransaction.getSequenceVariantOut("indexOrdered")
        )
        if buildState.isDefaultStructure:
            # if outputDirPath is None: # This codebase does things to you.
            #     outputDirPath += 'structure/'
            log.debug("Generating default structure")
        log.debug("The outputDirPath is: " + outputDirPath)
        log.debug("Here is the input to the builder.")
        log.debug(buildState)
        log.debug("gmmlConformerInfo:")
        log.debug(gmmlConformerInfo)
        builder.GenerateSpecific3DStructure(gmmlConformerInfo, outputDirPath)
        log.debug("just did builder.GenerateSpecific3DStructure")
    except Exception as error:
        log.debug(
            "Just about to call generateCommonParserNotice with the outgoing project.  The transaction_out is :   "
        )
        log.debug(thisTransaction.transaction_out.json(indent=2))
        thisTransaction.generateCommonParserNotice(
            noticeBrief="InvalidInputPayload", exitMessage=str(error)
        )
        thisTransaction.build_outgoing_string()
        return thisTransaction  # do this or no?  # if the process has altered this Transaction, then yes
    if thisBuildOptions.mdMinimize is False:
        log.debug("mdMinimize is false and this is the gmmlConformerInfo : ")
        log.debug(gmmlConformerInfo)
        return gmmlConformerInfo
    # Generate JSOn to tell mmservice/amber that there is a job to do
    # TODO  make filling this in use a class in amber/io.py
    amberSubmissionJson = (
        '{ \
    "context":"Sequence-Build3DStructure", \
    "molecularSystemType":"Glycan", \
    "molecularModelingJobType":"Prep_and_Minimization", \
    "jobID":"'
        + pUUID
        + '", \
    "localWorkingDirectory":"'
        + outputDirPath
        + '", \
    "comment":"initiated by gemsModules/sequence"\
    }'
    )
    log.debug(amberSubmissionJson)
    from gemsModules.deprecated.mmservice.amber.amber import manageIncomingString

    # Using multiprocessing for this function call.
    manageIncomingString(amberSubmissionJson)
    return gmmlConformerInfo


# This poor code is a result of how the combinations are generated in
# structureinfo.generateCombinationsFromRotamerData().


def populateGMMLConformerInfoStruct(
    buildState: sequenceio.Single3DStructureBuildDetails,
):
    log.info("populateGMMLConformerInfoStruct() was called.")
    # example buildState.sequenceConformation:
    # ('6', 'h', '-g', '6', 'o', 'gg', '9', 'h', '-g', '9', 'o', 'gg', '10', 'o', 'gg', '13', 'h', '-g', '13', 'o', 'gg', '14', 'o', 'tg', '16', 'h', '-g', '16', 'o', 'tg')
    try:
        gmmlConformerInfo = gmml2.single_rotamer_info_vector()
        log.debug("buildState.sequenceConformation, is : ")
        log.debug(buildState.sequenceConformation)
        for rotList in divideListIntoChunks(buildState.sequenceConformation, 3):
            singleRotamerInfo = gmml2.SingleRotamerInfo()
            singleRotamerInfo.linkageIndex = rotList[0]
            singleRotamerInfo.dihedralName = rotList[1]
            singleRotamerInfo.selectedRotamer = rotList[2]
            gmmlConformerInfo.push_back(singleRotamerInfo)
            # singleRotamerInfo.numericValue = conf['numericValue'] # Not supported at GMML or gems level yet.
            log.debug(
                "LinkageLabel: "
                + rotList[0]
                + ", dihedralName: "
                + rotList[1]
                + ", rotamer: "
                + rotList[2]
            )
    except Exception as error:
        log.error("Could not populateGMMLConformerInfoStruct: " + str(error))
        raise error
    log.debug(
        "About to return a gmmlConformerInfo and it is :  >>>"
        + str(gmmlConformerInfo)
        + "<<<"
    )
    return gmmlConformerInfo


def divideListIntoChunks(l, n):
    log.debug("l is this thing:  " + repr(l))
    log.debug("l is this content : " + str(l))
    log.debug("n is this thing:  " + repr(n))
    log.debug("n is this content : " + str(n))
    for i in range(0, len(l), n):
        yield l[i : i + n]


# @brief Pass a sequence string, get a builder for that sequence.
# @param String sequence - GLYCAM Condensed string sequence.
#   @return CarbohydrateBuilder object from gmml.


def getCbBuilderForSequence(sequence: str):
    # log.info("getCbBuilderForSequence() was called.\n")
    log.debug("Instantiating the carbohydrateBuilder.")
    builder = gmml2.carbohydrateBuilder(sequence)
    return builder    

def main():
    log.info("buildFromSequence.py was called.")
    log.info("The main function in buildFromSequence.py doesn't do anything.")


if __name__ == "__main__":
    main()
