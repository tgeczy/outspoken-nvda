package com.outspoken.tts

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class ZipImportTest {
    @get:Rule val temp = TemporaryFolder()

    /** The shape the desktop extractor makes, under `prefix`: two engines
     * and two voice folders, with the marker files the catalogue wants. */
    private fun data(prefix: String): Map<String, ByteArray> = linkedMapOf(
        prefix + "macintalk2/Cecy_1.bin" to "cecy one".toByteArray(),
        prefix + "macintalk2/Cecy_3.bin" to "cecy three".toByteArray(),
        prefix + "macintalk2/ttss_0.bin" to byteArrayOf(1, 2, 3),
        prefix + "macintalkpro/gtse_1.bin" to "pro".toByteArray(),
        prefix + "macintalkpro/datafork.bin" to "lexicon".toByteArray(),
        prefix + "macintalkpro/rsrcfork.bin" to "resources".toByteArray(),
        prefix + "voices/Ben/ttvd_1.bin" to byteArrayOf(0, 1, 2, 3, 127),
        prefix + "voices/Bruce/ttvd_110.bin" to byteArrayOf(9, 9),
        prefix + "voices/Bruce/rsrcfork.bin" to byteArrayOf(4),
    )

    private fun archive(entries: Map<String, ByteArray>): File = temp.newFile().also { file ->
        // No explicit directory entries: common ZIP writers omit them.
        ZipOutputStream(file.outputStream()).use { zip ->
            for ((name, bytes) in entries) {
                zip.putNextEntry(ZipEntry(name)); zip.write(bytes); zip.closeEntry()
            }
        }
    }

    private fun sources(file: File) = listOf(ZipImport.source(file),
        ZipImport.Source(file.name, file.length(), { file.inputStream() }))

    /** A zip whose names are written in `charset` with no UTF-8 flag on
     * them, which is what an older Windows or DOS tool makes, and 7-Zip by
     * default. */
    private fun archiveIn(charset: java.nio.charset.Charset, entries: Map<String, ByteArray>): File =
        temp.newFile().also { file ->
            ZipOutputStream(file.outputStream(), charset).use { zip ->
                for ((name, bytes) in entries) {
                    zip.putNextEntry(ZipEntry(name)); zip.write(bytes); zip.closeEntry()
                }
            }
        }

    /** outspoken-speech#20 (ssi263-speech#54 and panthera-speech#42, the same
     * class).  The check read a name without the UTF-8 flag as Latin-1; the
     * extraction, and the check of a source that cannot be seeked, read it
     * as UTF-8 and threw on the first byte that is not: one stray readme with
     * an accent in its name refused the whole zip -- after OK had been
     * pressed, when the source was a file. */
    @Test fun aZipWithANameInADosCodePageImports() {
        val entries = linkedMapOf(
            "outspoken/L\u00e9ame.txt" to "lee esto".toByteArray(),
            "outspoken/macintalk3/ttvi_10.bin" to byteArrayOf(1),
            "outspoken/macintalk3/ttvi_8.bin" to byteArrayOf(2),
            "outspoken/macintalk3/ttvi_9.bin" to byteArrayOf(3),
            "outspoken/macintalk3/L\u00c9EME.TXT" to byteArrayOf(4),
            "outspoken/f\u00fcr.txt" to byteArrayOf(5))
        for (charset in listOf("IBM437", "IBM850", "windows-1252")) {
            val file = archiveIn(java.nio.charset.Charset.forName(charset), entries)
            for (source in sources(file)) {
                val plan = ZipImport.inspect(source)
                assertNull("$charset: ${plan.refusal}", plan.refusal)
                assertEquals(charset, listOf("macintalk3"), plan.units)
                val root = temp.newFolder()
                assertEquals(charset, listOf("macintalk3"),
                    ZipImport.extract(source, plan, root, { _, _ -> }, { false }))
                assertArrayEquals(byteArrayOf(1), File(root, "macintalk3/ttvi_10.bin").readBytes())
                assertArrayEquals(byteArrayOf(3), File(root, "macintalk3/ttvi_9.bin").readBytes())
                // The readme inside the engine folder lands too, under
                // whatever its bytes read as: four files, none lost.
                assertEquals(charset, 4, File(root, "macintalk3").list()!!.size)
            }
        }
    }

    /** macOS's Archive Utility writes UTF-8 names and sets no flag.  The
     * check read the wrapper folder's name one way and the extraction
     * another, so no file matched the plan and the import failed as
     * "incomplete".  Both now read a name by the same rule. */
    @Test fun aMacZipWithAnAccentedWrapperFolderImports() {
        val wrapper = "M\u00fasica y voz/outspoken/"
        // UTF-8 bytes, no flag: written as the Latin-1 reading of those bytes.
        val asMacWritesIt = data(wrapper).mapKeys { (name, _) ->
            String(name.toByteArray(Charsets.UTF_8), Charsets.ISO_8859_1) }
        val file = archiveIn(Charsets.ISO_8859_1, asMacWritesIt)
        for (source in sources(file)) {
            val plan = ZipImport.inspect(source)
            assertNull(plan.refusal, plan.refusal)
            assertEquals(listOf("macintalk2", "macintalkpro", "voices"), plan.units)
            val root = temp.newFolder()
            assertEquals(listOf("macintalk2", "macintalkpro", "voices"),
                ZipImport.extract(source, plan, root, { _, _ -> }, { false }))
            for ((name, bytes) in data(""))
                assertArrayEquals(name, bytes, File(root, name).readBytes())
        }
    }

    /** ...and a zip that does set the flag is read as UTF-8, as before. */
    @Test fun aFlaggedZipWithAnAccentedWrapperFolderStillImports() {
        val file = archive(data("M\u00fasica y voz/outspoken/"))
        for (source in sources(file)) {
            val plan = ZipImport.inspect(source)
            assertNull(plan.refusal, plan.refusal)
            val root = temp.newFolder()
            ZipImport.extract(source, plan, root, { _, _ -> }, { false })
            for ((name, bytes) in data(""))
                assertArrayEquals(name, bytes, File(root, name).readBytes())
        }
    }

    /** panthera-speech#41, the same fault here.  The worker process has the
     * engine open, and an import replaced the folders under it without a
     * word; removal has always retired the worker first.  The import now
     * hands the whole swap to its caller, once, when the zip is on disk and
     * nothing has been replaced -- so the caller can stop the worker and keep
     * another from starting until the last folder is in place -- and never
     * for an import that fails or is cancelled before that. */
    @Test fun theSwapIsHandedOverOnceWithEverythingStillInPlace() {
        val file = archive(data("outspoken/"))
        for (source in sources(file)) {
            val root = temp.newFolder()
            val old = File(root, "macintalk2/stale.bin").apply { parentFile!!.mkdirs(); writeBytes(byteArrayOf(6)) }
            val oldVoice = File(root, "voices/Bruce/old.bin").apply { parentFile!!.mkdirs(); writeBytes(byteArrayOf(8)) }
            fun state() = "old=${old.exists()} oldVoice=${oldVoice.exists()} " +
                "new=${File(root, "macintalk2/Cecy_1.bin").exists()} pro=${File(root, "macintalkpro").exists()} " +
                "voice=${File(root, "voices/Bruce/ttvd_110.bin").exists()}"
            val seen = ArrayList<String>()
            ZipImport.extract(source, ZipImport.inspect(source), root, { _, _ -> }, { false }) { swap ->
                seen.add("before " + state()); swap(); seen.add("after " + state())
            }
            assertEquals(listOf(
                "before old=true oldVoice=true new=false pro=false voice=false",
                "after old=false oldVoice=false new=true pro=true voice=true"), seen)
        }
    }

    @Test fun aCancelledImportSwapsNothing() {
        val root = temp.newFolder()
        val file = archive(data(""))
        var polls = 0
        var swaps = 0
        try {
            ZipImport.extract(ZipImport.source(file), ZipImport.inspect(ZipImport.source(file)), root,
                { _, _ -> }, { ++polls > 2 }) { swap -> swaps++; swap() }
            fail("expected the cancel")
        } catch (e: ZipImport.Cancelled) { /* expected */ }
        assertEquals(0, swaps)
    }

    /** A zip whose second folder turns out incomplete replaces nothing:
     * every folder of the plan is known to be there before the first is
     * touched, and the swap is not begun. */
    @Test fun nothingIsReplacedUnlessEveryFolderInThePlanArrived() {
        val whole = archive(data("outspoken/"))
        val plan = ZipImport.inspect(ZipImport.source(whole))
        assertEquals(listOf("macintalk2", "macintalkpro", "voices"), plan.units)
        // The same plan, read from a zip that has lost MacinTalk Pro since.
        val cut = archive(data("outspoken/").filterKeys { !it.contains("/macintalkpro/") })
        val root = temp.newFolder()
        val old = File(root, "macintalk2/stale.bin").apply { parentFile!!.mkdirs(); writeBytes(byteArrayOf(6)) }
        var swaps = 0
        try {
            ZipImport.extract(ZipImport.Source(cut.name, cut.length(), { cut.inputStream() }), plan, root,
                { _, _ -> }, { false }) { swap -> swaps++; swap() }
            fail("an import with a folder missing reported success")
        } catch (e: java.io.IOException) {
            assertTrue(e.message, e.message!!.contains("macintalkpro"))
        }
        assertEquals(0, swaps)
        assertTrue("MacinTalk 2 was replaced before MacinTalk Pro was found missing", old.exists())
        assertEquals(listOf("macintalk2"), root.list()!!.toList())
    }

    /** The trap in a parameter that is a function taking a function: a
     * caller that forgets to run what it is handed would import nothing and
     * be told it had.  It is told otherwise. */
    @Test fun aCallerThatDoesNotRunTheSwapIsNotToldItWorked() {
        val root = temp.newFolder()
        val file = archive(data(""))
        try {
            ZipImport.extract(ZipImport.source(file), ZipImport.inspect(ZipImport.source(file)), root,
                { _, _ -> }, { false }) { }
            fail("an import that swapped nothing reported success")
        } catch (e: java.io.IOException) { /* expected */ }
        assertEquals(emptyList<String>(), root.list()!!.toList())
    }

    /** A check that outlives its screen can be told to stop reading: a
     * source that cannot be seeked is read to its end, and one that stalls
     * would otherwise be read for ever. */
    @Test fun aCheckThatIsCancelledStopsReading() {
        val file = archive(data("outspoken/"))
        var reads = 0
        val source = ZipImport.Source(file.name, file.length(), { file.inputStream() })
        try {
            ZipImport.inspect(source) { ++reads > 2 }
            fail("expected the cancel")
        } catch (e: ZipImport.Cancelled) { /* expected */ }
        assertNull(ZipImport.inspect(source) { false }.refusal)
    }

    @Test fun everyWrapperImportsFlatFromFilesAndStreams() {
        for (prefix in listOf("", "outspoken/", "OUTSPOKEN/", "outspoken-data/",
                "outspoken-data/outspoken/", "macintalk/outspoken/", "My Backup/outspoken/")) {
            val entries = data(prefix)
            val file = archive(entries + ("unrelated.txt" to byteArrayOf(9)))
            for (source in sources(file)) {
                val plan = ZipImport.inspect(source)
                assertNull("$prefix: ${plan.refusal}", plan.refusal)
                assertEquals("$prefix", listOf("macintalk2", "macintalkpro", "voices"), plan.units)
                assertEquals(2, plan.found.first { it.unit == "voices" }.voices)
                val root = temp.newFolder()
                assertEquals(listOf("macintalk2", "macintalkpro", "voices"),
                    ZipImport.extract(source, plan, root, { _, _ -> }, { false }))
                for ((name, bytes) in entries)
                    assertArrayEquals(name, bytes, File(root, name.removePrefix(prefix)).readBytes())
                assertEquals(setOf("macintalk2", "macintalkpro", "voices"), root.list()!!.toSet())
                assertFalse(File(root, "unrelated.txt").exists())
            }
        }
    }

    @Test fun anEngineFolderIsKnownByItsMarkerWhateverItIsCalled() {
        val file = archive(linkedMapOf(
            "stuff/MT3/ttvi_10.bin" to byteArrayOf(1), "stuff/MT3/ttvi_8.bin" to byteArrayOf(2),
            "stuff/MT3/ttvi_9.bin" to byteArrayOf(3), "stuff/MT3/ttss_0.bin" to byteArrayOf(4)))
        val plan = ZipImport.inspect(ZipImport.source(file))
        assertNull(plan.refusal)
        assertEquals(listOf("macintalk3"), plan.units)
        val root = temp.newFolder()
        ZipImport.extract(ZipImport.source(file), plan, root, { _, _ -> }, { false })
        assertTrue(File(root, "macintalk3/ttvi_10.bin").isFile)
        assertFalse(File(root, "stuff").exists())
    }

    @Test fun voicesMergeAndAnEngineIsReplaced() {
        val root = temp.newFolder()
        File(root, "voices/Fred").mkdirs(); File(root, "voices/Fred/ttvd_1.bin").writeBytes(byteArrayOf(7))
        File(root, "voices/Bruce").mkdirs(); File(root, "voices/Bruce/old.bin").writeBytes(byteArrayOf(8))
        File(root, "macintalk2").mkdirs(); File(root, "macintalk2/stale.bin").writeBytes(byteArrayOf(6))
        val file = archive(data("outspoken/"))
        val plan = ZipImport.inspect(ZipImport.source(file))
        ZipImport.extract(ZipImport.source(file), plan, root, { _, _ -> }, { false })
        assertTrue("a voice not in the zip stays", File(root, "voices/Fred/ttvd_1.bin").isFile)
        assertFalse("a voice in the zip is replaced whole", File(root, "voices/Bruce/old.bin").exists())
        assertTrue(File(root, "voices/Bruce/ttvd_110.bin").isFile)
        assertFalse("an engine folder is replaced whole", File(root, "macintalk2/stale.bin").exists())
        assertTrue(File(root, "macintalk2/Cecy_1.bin").isFile)
        assertFalse(File(root, "voices" + ZipImport.IMPORTING).exists())
    }

    @Test fun aPantheraZipIsSaidToBeOne() {
        val file = archive(linkedMapOf(
            "lion/Speech/Synthesizers/MacinTalk.SpeechSynthesizer/Contents/MacOS/MacinTalk" to byteArrayOf(1)))
        val plan = ZipImport.inspect(ZipImport.source(file))
        assertNotNull(plan.refusal)
        assertTrue(plan.refusal!!, plan.refusal!!.contains("Panthera"))
    }

    @Test fun nothingRecognisableIsRefusedWithHelp() {
        val file = archive(linkedMapOf("photos/cat.jpg" to byteArrayOf(1), "notes.txt" to byteArrayOf(2)))
        val plan = ZipImport.inspect(ZipImport.source(file))
        assertNotNull(plan.refusal)
        assertTrue(plan.refusal!!, plan.refusal!!.contains("macintalk1"))
    }

    @Test fun theSameFolderTwiceIsRefused() {
        val file = archive(data("a/") + data("b/"))
        val plan = ZipImport.inspect(ZipImport.source(file))
        assertNotNull(plan.refusal)
        assertTrue(plan.refusal!!, plan.refusal!!.contains("twice"))
    }

    @Test fun aPathThatEscapesRefusesTheWholeZip() {
        val file = archive(data("") + ("macintalk2/../../escape.bin" to byteArrayOf(1)))
        for (source in sources(file)) {
            val plan = ZipImport.inspect(source)
            assertNotNull(plan.refusal)
            assertTrue(plan.refusal!!, plan.refusal!!.contains("leaves its own folder"))
        }
    }

    @Test fun finderNoiseAndBackslashesAreTolerated() {
        val file = archive(linkedMapOf(
            "outspoken\\macintalk2\\Cecy_1.bin" to byteArrayOf(1),
            "outspoken\\macintalk2\\Cecy_3.bin" to byteArrayOf(2),
            "__MACOSX/outspoken/macintalk2/._Cecy_1.bin" to byteArrayOf(3),
            "outspoken/.DS_Store" to byteArrayOf(4)))
        val plan = ZipImport.inspect(ZipImport.source(file))
        assertNull(plan.refusal)
        assertEquals(listOf("macintalk2"), plan.units)
        assertEquals(2, plan.found[0].files)
    }

    @Test fun aCancelledImportLeavesNothingBehind() {
        val root = temp.newFolder()
        val file = archive(data(""))
        val plan = ZipImport.inspect(ZipImport.source(file))
        var polls = 0
        try {
            ZipImport.extract(ZipImport.source(file), plan, root, { _, _ -> }, { ++polls > 2 })
            fail("expected the cancel")
        } catch (e: ZipImport.Cancelled) { /* expected */ }
        assertEquals(emptyList<String>(), root.list()!!.toList())
    }
}
